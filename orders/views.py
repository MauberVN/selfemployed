import re
from datetime import date, datetime, time

from django.conf import settings
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Case, DecimalField, F, IntegerField, Q, Sum, Value, When
from django.db.models.functions import Coalesce
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import get_language
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from core.dialog import dialog_only

from . import rules
from .deadlines import WindowError, deadline_event, parse_window
from .forms import OrderForm, OrderItemEditFormSet, OrderItemFormSet
from .models import ArchivedOrder, ArchivedOrderItem, Order
from clients.fields import remember_code
from clients.phone import split_phone
from preferences.store import get_preferences

from .services import (
    ArchiveNotAllowedError,
    InvalidDatesError,
    NotFoundError,
    OrderItemData,
    OrderServiceError,
    change_status,
    create_order,
    delete_archived_order,
    delete_order,
    update_order,
)

PAGE_SIZE = 25
ITEM_PREFIX = "items"

MODE_ARCHIVE = "archive"
MODE_DISCARD = "discard"

_MONEY_FIELD = DecimalField(max_digits=14, decimal_places=2)


def _total():
    """Sum of the lines of an order (not stored in the database)."""
    return Coalesce(Sum(F("items__quantity") * F("items__unit_price")), Value(0), output_field=_MONEY_FIELD)


def _query_string(request):
    params = request.GET.copy()
    params.pop("page", None)
    encoded = params.urlencode()
    return f"{encoded}&" if encoded else ""


# ------------------------------------------------------------------------ calendar


def _calendar_config():
    """Everything the calendar script needs, with the texts already translated."""
    return {
        "eventsUrl": reverse("orders:calendar_events"),
        "timeZone": settings.TIME_ZONE,
        "locale": get_language() or settings.LANGUAGE_CODE,
        "spriteUrl": static("vendor/bootstrap-icons/bootstrap-icons.svg"),
        "newOrderUrl": reverse("orders:create"),
        "labels": {
            "today": _("Сегодня"),
            "prev": _("Предыдущий месяц"),
            "next": _("Следующий месяц"),
            "newOrder": _("Новый заказ"),
            "noEvents": _("На этот день нет заказов"),
            "more": _("ещё %d"),
        },
    }


def order_calendar(request):
    return render(request, "orders/calendar.html", {"config": _calendar_config()})


@require_GET
def calendar_events(request):
    """Deadlines of accepted orders inside the period [start, end) as FullCalendar events."""
    try:
        start, end = parse_window(request.GET)
    except WindowError:
        return JsonResponse({"error": _("Не удалось прочитать период")}, status=400)
    # The partial index orders_active_planned_idx holds exactly these rows.
    orders = (
        Order.objects.filter(status=rules.ACCEPTED, planned_at__gte=start, planned_at__lt=end)
        .select_related("client")
        .order_by("planned_at", "pk")
    )
    return JsonResponse([deadline_event(order) for order in orders], safe=False)


# ---------------------------------------------------------------------------- list

STATUS_FILTERS = ("accepted", "completed", "canceled")
ORDER_SORTS = {"id": "pk", "accepted": "accepted_at", "planned": "planned_at", "total": "total"}


def _chosen(request, name, allowed):
    """The ticked values of a column filter; an empty list means "everything" (also when
    every box is ticked)."""
    chosen = [value for value in allowed if value in request.GET.getlist(name)]
    return [] if len(chosen) == len(allowed) else chosen


def _sorting(request, fields, default):
    """(value of ?sort=, ordering) limited to the known columns."""
    value = request.GET.get("sort", default)
    if value.lstrip("-") not in fields:
        value = default
    field = fields[value.lstrip("-")]
    expression = F(field).desc() if value.startswith("-") else F(field).asc()
    return value, [expression, "-pk" if value.startswith("-") else "pk"]


def order_list(request):
    query = request.GET.get("q", "").strip()
    statuses = _chosen(request, "s", STATUS_FILTERS)
    sort, ordering = _sorting(request, ORDER_SORTS, "-accepted")

    orders = Order.objects.select_related("client").annotate(total=_total())
    if query:
        digits = re.sub(r"\D", "", query)
        condition = (
            Q(client__name__icontains=query)
            | Q(description__icontains=query)
            | Q(items__service__name__icontains=query)
        )
        if query[0] in "№#" and query[1:].strip().isdigit() and len(digits) <= 9:
            condition = Q(pk=int(digits))  # "№7" means exactly this order
        elif digits:
            condition |= Q(client__phone__contains=digits)
            if len(digits) <= 9 and query.isdigit():
                condition |= Q(pk=int(digits))
        matching = Order.objects.filter(condition).values("pk")
        orders = orders.filter(pk__in=matching)
    if statuses:
        orders = orders.filter(status__in=statuses)

    if sort == "planned":
        # by the nearest deadline: the orders that still have to be done come first
        ordering.insert(0, Case(When(status=Order.Status.ACCEPTED, then=0), default=1, output_field=IntegerField()))

    page = Paginator(orders.order_by(*ordering), PAGE_SIZE).get_page(request.GET.get("page"))
    return render(
        request,
        "orders/list.html",
        {
            "page_obj": page,
            "query": query,
            "statuses": statuses,
            "status_choices": Order.Status.choices,
            "sort": sort,
            "is_filtered": bool(query or statuses),
            "can_reset": bool(query or statuses) or sort != "-accepted",
            "query_string": _query_string(request),
            "total_count": Order.objects.count(),
        },
    )


# ---------------------------------------------------------------------------- detail

def order_detail(request, pk):
    order = get_object_or_404(Order.objects.select_related("client"), pk=pk)
    items = list(order.items.select_related("service").order_by("pk"))
    total = sum((item.quantity * item.unit_price for item in items), 0)
    for item in items:
        item.line_total = item.quantity * item.unit_price
    return render(
        request,
        "orders/detail.html",
        {
            "order": order,
            "items": items,
            "total": total,
            "no_deadline": rules.has_no_deadline(order.accepted_at, order.planned_at),
            "transitions": [(value, label) for value, label in Order.Status.choices if value != order.status
                            # "complete" and "cancel" only for an accepted order; a closed one can only be returned
                            and Order.Status.ACCEPTED in (value, order.status)],
        },
    )


STATUS_MESSAGES = {
    Order.Status.COMPLETED: _("Заказ №%(n)d завершён"),
    Order.Status.CANCELED: _("Заказ №%(n)d отменён"),
    Order.Status.ACCEPTED: _("Заказ №%(n)d снова в статусе «Принят»"),
}


@require_POST
def order_status(request, pk):
    status = request.POST.get("status", "")
    try:
        order = change_status(pk, status)
    except NotFoundError:
        messages.error(request, _("Заказ не найден: возможно, он уже удалён"))
        return redirect("orders:index")
    except OrderServiceError as error:
        messages.error(request, str(error))
        return redirect("orders:detail", pk=pk)
    messages.success(request, STATUS_MESSAGES[order.status] % {"n": order.pk})
    return redirect("orders:detail", pk=pk)


# ---------------------------------------------------------------------------- create / edit

def _formset(request, initial=None):
    return OrderItemFormSet(request.POST or None, prefix=ITEM_PREFIX, initial=initial)


def _use_chosen_client(request):
    """The "substitute this client" button of the duplicate-phone error (the page script does it
    on the spot; this is the way without JavaScript): the client is put into the submitted data
    and the form is shown again. Nothing is saved."""
    chosen = request.POST.get("use_client")
    if not chosen:
        return None
    data = request.POST.copy()
    data["client"] = chosen
    data["new_phone"] = ""
    data["new_name"] = ""
    return data


def _day_initial(value):
    """The dates of a new order started from a day of the calendar.

    Today or a past day is the date of acceptance. An order cannot be accepted in the future
    (it could not be completed before that day), so a future day becomes the planned date.
    """
    try:
        day = date.fromisoformat(value or "")
    except ValueError:
        return {}
    now = timezone.localtime()
    if day > now.date():
        return {"planned_at": timezone.make_aware(datetime.combine(day, time(23, 59)))}
    return {"accepted_at": timezone.make_aware(datetime.combine(day, now.time().replace(second=0, microsecond=0)))}


@require_http_methods(["GET", "POST"])
@dialog_only
def order_create(request):
    posted = request.method == "POST"
    substituted = _use_chosen_client(request) if posted else None
    data = (substituted or request.POST) if posted else None
    initial = None
    if not posted:
        initial = {"client": request.GET.get("client"), **_day_initial(request.GET.get("date"))}
    form = OrderForm(data, initial=initial)
    formset = OrderItemFormSet(data, prefix=ITEM_PREFIX)

    if posted and substituted is None and form.is_valid() and formset.is_valid():
        changes = [c for c in formset.changes() if not c.delete]
        try:
            with transaction.atomic():
                client = form.cleaned_data.get("client")
                if client is None:
                    client = form.new_client()
                    client.save()
                    remember_code(split_phone(client.phone)[0])
                order = create_order(
                    client,
                    [OrderItemData(c.service, c.quantity, c.unit_price) for c in changes],
                    description=form.cleaned_data["description"],
                    accepted_at=form.cleaned_data.get("accepted_at"),
                    planned_at=form.cleaned_data.get("planned_at"),
                )
        except InvalidDatesError:
            form.mark_dates()
        except OrderServiceError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, _("Заказ №%(n)d добавлен") % {"n": order.pk})
            return redirect("orders:detail", pk=order.pk)
    return render(
        request,
        "orders/form.html",
        {
            "form": form,
            "formset": formset,
            "order": None,
            "item_prefix": ITEM_PREFIX,
        },
    )


@require_http_methods(["GET", "POST"])
@dialog_only
def order_edit(request, pk):
    order = get_object_or_404(Order.objects.select_related("client"), pk=pk)
    items = list(order.items.order_by("pk"))
    item_initial = [
        {"item_id": i.pk, "service": i.service_id, "quantity": i.quantity, "unit_price": i.unit_price}
        for i in items
    ]
    posted = request.method == "POST"
    form = OrderForm(
        request.POST if posted else None,
        order=order,
        initial={
            "client": order.client_id,
            "description": order.description,
            "accepted_at": order.accepted_at,
            "planned_at": order.planned_at,
            "completed_at": order.completed_at,
            "canceled_at": order.canceled_at,
        },
    )
    formset = OrderItemEditFormSet(request.POST if posted else None, prefix=ITEM_PREFIX, initial=item_initial)

    substituted = _use_chosen_client(request) if posted else None
    if substituted is not None:
        form = OrderForm(substituted, order=order)
    if posted and substituted is None and form.is_valid() and formset.is_valid():
        try:
            client = form.cleaned_data.get("client")
            if client is None:
                client = form.new_client()
            with transaction.atomic():
                if client.pk is None:
                    client.save()
                    remember_code(split_phone(client.phone)[0])
                update_order(
                    order.pk,
                    client=client,
                    description=form.cleaned_data["description"],
                    items=formset.changes(),
                    accepted_at=form.cleaned_data.get("accepted_at"),
                    planned_at=form.cleaned_data.get("planned_at"),
                    completed_at=form.cleaned_data.get("completed_at"),
                    canceled_at=form.cleaned_data.get("canceled_at"),
                )
        except NotFoundError:
            messages.error(request, _("Заказ не найден: возможно, он уже удалён"))
            return redirect("orders:index")
        except InvalidDatesError:
            form.mark_dates()
        except OrderServiceError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, _("Изменения заказа №%(n)d сохранены") % {"n": order.pk})
            return redirect("orders:detail", pk=order.pk)
    return render(request, "orders/form.html", {"form": form, "formset": formset, "order": order, "item_prefix": ITEM_PREFIX})


# ---------------------------------------------------------------------------- delete

@require_http_methods(["GET", "POST"])
def order_delete(request, pk):
    """Deletion dialog. A closed order can be archived (statistics only) or deleted for good;
    an accepted order can only be deleted: there is nothing to archive yet."""
    order = get_object_or_404(Order.objects.select_related("client"), pk=pk)
    closed = order.status != Order.Status.ACCEPTED
    items = list(order.items.select_related("service").order_by("pk"))
    total = sum((i.quantity * i.unit_price for i in items), 0)
    # The setting "what to do on deletion" can fix the choice; "ask" leaves it to the dialog.
    rule = get_preferences().order_rule(order.status)
    fixed_mode = {"archive": MODE_ARCHIVE, "discard": MODE_DISCARD}.get(rule) if closed else None
    mode_error = False

    if request.method == "POST":
        if not closed:
            mode = MODE_DISCARD
        else:
            mode = fixed_mode or request.POST.get("mode")
        if mode not in (MODE_ARCHIVE, MODE_DISCARD):
            mode_error = True
        else:
            try:
                archived = delete_order(order, archive=(mode == MODE_ARCHIVE))
            except ArchiveNotAllowedError:
                messages.error(request, _("Незавершённый заказ нельзя сохранить в архив"))
                return redirect("orders:delete", pk=pk)
            except NotFoundError:
                messages.error(request, _("Заказ уже удалён"))
                return redirect("orders:index")
            if archived is not None:
                messages.success(request, _("Заказ №%(n)d сохранён в архив") % {"n": pk})
            else:
                messages.success(request, _("Заказ №%(n)d удалён") % {"n": pk})
            return redirect("orders:index")

    return render(
        request,
        "orders/delete.html",
        {
            "order": order,
            "items": items,
            "total": total,
            "closed": closed,
            "fixed_mode": fixed_mode,
            "mode_error": mode_error,
        },
    )


# ---------------------------------------------------------------------------- archive

ARCHIVE_FILTERS = ("completed", "canceled")
ARCHIVE_SORTS = {"id": "pk", "accepted": "accepted_at", "closed": "closed_at", "total": "total"}


def archive_list(request):
    query = request.GET.get("q", "").strip()
    statuses = _chosen(request, "s", ARCHIVE_FILTERS)
    sort, ordering = _sorting(request, ARCHIVE_SORTS, "-accepted")
    archived = ArchivedOrder.objects.annotate(
        total=Coalesce(Sum(F("items__quantity") * F("items__unit_price")), Value(0), output_field=_MONEY_FIELD),
        closed_at=Coalesce("completed_at", "canceled_at"),
    ).prefetch_related("items")
    if query:
        matching = ArchivedOrderItem.objects.filter(service_name__icontains=query).values("archived_order_id")
        archived = archived.filter(pk__in=matching)
    if statuses:
        archived = archived.filter(status__in=statuses)
    page = Paginator(archived.order_by(*ordering), PAGE_SIZE).get_page(request.GET.get("page"))
    return render(
        request,
        "orders/archive_list.html",
        {
            "page_obj": page,
            "query": query,
            "statuses": statuses,
            "status_choices": [c for c in Order.Status.choices if c[0] in ARCHIVE_FILTERS],
            "sort": sort,
            "is_filtered": bool(query or statuses),
            "can_reset": bool(query or statuses) or sort != "-accepted",
            "query_string": _query_string(request),
            "total_count": ArchivedOrder.objects.count(),
        },
    )


@require_http_methods(["GET", "POST"])
def archive_delete(request, pk):
    record = get_object_or_404(ArchivedOrder.objects.prefetch_related("items"), pk=pk)
    if request.method == "POST":
        try:
            delete_archived_order(pk)
        except NotFoundError:
            messages.error(request, _("Запись архива уже удалена"))
        else:
            messages.success(request, _("Запись архива №%(n)d удалена") % {"n": pk})
        return redirect("orders:archive")
    total = sum((i.quantity * i.unit_price for i in record.items.all()), 0)
    return render(request, "orders/archive_delete.html", {"record": record, "total": total})
