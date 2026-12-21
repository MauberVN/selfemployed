import re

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

from . import rules
from .deadlines import WindowError, deadline_event, parse_window
from .forms import OrderForm, OrderItemEditFormSet, OrderItemFormSet
from .models import ArchivedOrder, ArchivedOrderItem, Order
from preferences.store import get_preferences

from .services import (
    ArchiveNotAllowedError,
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
            "month": _("Месяц"),
            "week": _("Неделя"),
            "list": _("Список"),
            "prev": _("Предыдущий период"),
            "next": _("Следующий период"),
            "currentPeriod": _("Текущий период"),
            "allDay": _("Весь день"),
            "noEvents": _("В этом периоде нет заказов со сроком."),
            "newOrder": _("Новый заказ"),
            "moreHint": _("Показать остальные заказы дня: $0"),
            "more": _("ещё %d"),
            "total": _("Заказов со сроком в этом периоде: %(count)s"),
            "overdue": _("просрочено: %(count)s"),
            "soon": _("скоро: %(count)s"),
        },
        "states": {
            rules.OVERDUE: _("Просрочен"),
            rules.SOON: _("Скоро"),
            rules.ON_TIME: _("В срок"),
        },
    }


def order_calendar(request):
    return render(
        request,
        "orders/calendar.html",
        {
            "config": _calendar_config(),
            "overdue_count": Order.objects.filter(rules.overdue_q()).count(),
        },
    )


@require_GET
def calendar_events(request):
    """Deadlines of accepted orders inside the period [start, end) as FullCalendar events."""
    try:
        start, end = parse_window(request.GET)
    except WindowError:
        return JsonResponse({"error": _("Не удалось прочитать период.")}, status=400)
    # The partial index orders_active_planned_idx holds exactly these rows.
    orders = (
        Order.objects.filter(status=rules.ACCEPTED, planned_at__gte=start, planned_at__lt=end)
        .select_related("client")
        .order_by("planned_at", "pk")
    )
    now = timezone.now()
    return JsonResponse([deadline_event(order, now) for order in orders], safe=False)


# ---------------------------------------------------------------------------- list

STATUS_FILTERS = ("all", "accepted", "overdue", "completed", "canceled")


def order_list(request):
    query = request.GET.get("q", "").strip()
    status = request.GET.get("s", "all")
    sort = request.GET.get("sort", "new")
    if status not in STATUS_FILTERS:
        status = "all"

    orders = Order.objects.select_related("client").annotate(total=_total())
    if query:
        digits = re.sub(r"\D", "", query)
        condition = (
            Q(client__name__icontains=query)
            | Q(description__icontains=query)
            | Q(items__service__name__icontains=query)
        )
        if digits:
            condition |= Q(client__phone__contains=digits)
            if len(digits) <= 9 and query.lstrip("№#").strip().isdigit():
                condition |= Q(pk=int(digits))
        matching = Order.objects.filter(condition).values("pk")
        orders = orders.filter(pk__in=matching)
    if status == "overdue":
        orders = orders.filter(rules.overdue_q())
    elif status != "all":
        orders = orders.filter(status=status)

    if sort == "deadline":
        orders = orders.order_by(
            Case(When(status=Order.Status.ACCEPTED, then=0), default=1, output_field=IntegerField()),
            "planned_at",
            "pk",
        )
    else:
        sort = "new"
        orders = orders.order_by("-accepted_at", "-pk")

    page = Paginator(orders, PAGE_SIZE).get_page(request.GET.get("page"))
    return render(
        request,
        "orders/list.html",
        {
            "page_obj": page,
            "query": query,
            "status": status,
            "sort": sort,
            "is_filtered": bool(query) or status != "all",
            "query_string": _query_string(request),
            "total_count": Order.objects.count(),
            "archive_count": ArchivedOrder.objects.count(),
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
            "overdue": rules.is_overdue(order.status, order.accepted_at, order.planned_at),
            "no_deadline": rules.has_no_deadline(order.accepted_at, order.planned_at),
            "transitions": [(value, label) for value, label in Order.Status.choices if value != order.status],
        },
    )


STATUS_MESSAGES = {
    Order.Status.COMPLETED: _("Заказ №%(n)d завершён."),
    Order.Status.CANCELED: _("Заказ №%(n)d отменён."),
    Order.Status.ACCEPTED: _("Заказ №%(n)d снова в статусе «Принят»."),
}


@require_POST
def order_status(request, pk):
    status = request.POST.get("status", "")
    try:
        order = change_status(pk, status)
    except NotFoundError:
        messages.error(request, _("Заказ не найден: возможно, он уже удалён."))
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
    """The "use this client" button of the duplicate-phone error: the client is substituted into
    the submitted data and the form is processed as usual."""
    chosen = request.POST.get("use_client")
    if not chosen:
        return request.POST
    data = request.POST.copy()
    data["client"] = chosen
    data["new_phone"] = ""
    data["new_name"] = ""
    return data


@require_http_methods(["GET", "POST"])
def order_create(request):
    posted = request.method == "POST"
    data = _use_chosen_client(request) if posted else None
    initial = {"client": request.GET.get("client")} if not posted else None
    form = OrderForm(data, initial=initial)
    formset = OrderItemFormSet(data, prefix=ITEM_PREFIX)

    if posted and form.is_valid() and formset.is_valid():
        changes = [c for c in formset.changes() if not c.delete]
        try:
            with transaction.atomic():
                client = form.cleaned_data.get("client")
                if client is None:
                    client = form.new_client()
                    client.save()
                order = create_order(
                    client,
                    [OrderItemData(c.service, c.quantity, c.unit_price) for c in changes],
                    description=form.cleaned_data["description"],
                    accepted_at=form.cleaned_data.get("accepted_at"),
                    planned_at=form.cleaned_data.get("planned_at"),
                )
        except OrderServiceError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, _("Заказ №%(n)d сохранён.") % {"n": order.pk})
            return redirect("orders:detail", pk=order.pk)
    return render(request, "orders/form.html", {"form": form, "formset": formset, "order": None, "item_prefix": ITEM_PREFIX})


@require_http_methods(["GET", "POST"])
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

    if posted and form.is_valid() and formset.is_valid():
        try:
            update_order(
                order.pk,
                client=form.cleaned_data["client"],
                description=form.cleaned_data["description"],
                items=formset.changes(),
                accepted_at=form.cleaned_data.get("accepted_at"),
                planned_at=form.cleaned_data.get("planned_at"),
                completed_at=form.cleaned_data.get("completed_at"),
                canceled_at=form.cleaned_data.get("canceled_at"),
            )
        except NotFoundError:
            messages.error(request, _("Заказ не найден: возможно, он уже удалён."))
            return redirect("orders:index")
        except OrderServiceError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, _("Изменения заказа №%(n)d сохранены.") % {"n": order.pk})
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
    default_mode = MODE_ARCHIVE if closed else None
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
                messages.error(request, _("Заказ «Принят» нельзя сохранить в статистике."))
                return redirect("orders:delete", pk=pk)
            except NotFoundError:
                messages.error(request, _("Заказ уже удалён."))
                return redirect("orders:index")
            if archived is not None:
                messages.success(request, _("Заказ №%(n)d удалён и сохранён в статистике.") % {"n": pk})
            else:
                messages.success(request, _("Заказ №%(n)d удалён без сохранения.") % {"n": pk})
            return redirect("orders:index")

    return render(
        request,
        "orders/delete.html",
        {
            "order": order,
            "items": items,
            "total": total,
            "closed": closed,
            "default_mode": default_mode,
            "fixed_mode": fixed_mode,
            "mode_error": mode_error,
        },
    )


# ---------------------------------------------------------------------------- archive

ARCHIVE_FILTERS = ("all", "completed", "canceled")


def archive_list(request):
    query = request.GET.get("q", "").strip()
    status = request.GET.get("s", "all")
    if status not in ARCHIVE_FILTERS:
        status = "all"
    archived = ArchivedOrder.objects.annotate(
        total=Coalesce(Sum(F("items__quantity") * F("items__unit_price")), Value(0), output_field=_MONEY_FIELD)
    ).prefetch_related("items")
    if query:
        matching = ArchivedOrderItem.objects.filter(service_name__icontains=query).values("archived_order_id")
        archived = archived.filter(pk__in=matching)
    if status != "all":
        archived = archived.filter(status=status)
    page = Paginator(archived.order_by("-accepted_at", "-pk"), PAGE_SIZE).get_page(request.GET.get("page"))
    return render(
        request,
        "orders/archive_list.html",
        {
            "page_obj": page,
            "query": query,
            "status": status,
            "is_filtered": bool(query) or status != "all",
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
            messages.error(request, _("Запись архива уже удалена."))
        else:
            messages.success(request, _("Запись архива №%(n)d удалена.") % {"n": pk})
        return redirect("orders:archive")
    total = sum((i.quantity * i.unit_price for i in record.items.all()), 0)
    return render(request, "orders/archive_delete.html", {"record": record, "total": total})
