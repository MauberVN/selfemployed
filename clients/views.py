import re

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, DecimalField, F, Q, Sum, Value
from django.db.models.functions import Coalesce, Lower, NullIf
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_http_methods

from core.templatetags.ui import display_name
from orders.models import Order
from preferences.store import get_preferences
from orders.services import ArchiveNotAllowedError, NotFoundError, delete_client

from .forms import ClientForm
from .models import Client

PAGE_SIZE = 25

FILTER_ALL = "all"
FILTER_ACTIVE = "active"
FILTER_NO_ORDERS = "none"


def _clients_with_counts():
    return Client.objects.annotate(
        orders_total=Count("orders", distinct=True),
        orders_accepted=Count("orders", filter=Q(orders__status=Order.Status.ACCEPTED), distinct=True),
        display=Coalesce(NullIf("name", Value("")), "phone"),
    )


def client_list(request):
    query = request.GET.get("q", "").strip()
    flt = request.GET.get("f", FILTER_ALL)
    clients = _clients_with_counts()

    if query:
        condition = Q(name__icontains=query)
        digits = re.sub(r"\D", "", query)
        if digits:
            condition |= Q(phone__contains=digits)
        clients = clients.filter(condition)
    if flt == FILTER_ACTIVE:
        clients = clients.filter(orders_accepted__gt=0)
    elif flt == FILTER_NO_ORDERS:
        clients = clients.filter(orders_total=0)
    else:
        flt = FILTER_ALL

    sort = request.GET.get("sort", "name")
    fields = {"name": Lower("display"), "orders": F("orders_total"), "accepted": F("orders_accepted")}
    if sort.lstrip("-") not in fields:
        sort = "name"
    column = fields[sort.lstrip("-")]
    ordering = column.desc() if sort.startswith("-") else column.asc()

    page = Paginator(clients.order_by(ordering, "pk"), PAGE_SIZE).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    query_string = params.urlencode()
    return render(
        request,
        "clients/list.html",
        {
            "page_obj": page,
            "query": query,
            "filter": flt,
            "sort": sort,
            "is_filtered": bool(query) or flt != FILTER_ALL,
            "query_string": f"{query_string}&" if query_string else "",
            "total_count": Client.objects.count(),
        },
    )


@require_http_methods(["GET", "POST"])
def client_create(request):
    form = ClientForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        client = form.save()
        messages.success(request, _("Клиент добавлен"))
        return redirect("clients:detail", pk=client.pk)
    return render(request, "clients/form.html", {"form": form, "client": None})


def client_detail(request, pk):
    client = get_object_or_404(Client, pk=pk)
    total = Sum(F("items__quantity") * F("items__unit_price"), output_field=DecimalField())
    orders = client.orders.annotate(total=Coalesce(total, Value(0), output_field=DecimalField())).order_by(
        "-accepted_at", "-pk"
    )
    return render(request, "clients/detail.html", {"client": client, "orders": orders})


@require_http_methods(["GET", "POST"])
def client_edit(request, pk):
    client = get_object_or_404(Client, pk=pk)
    form = ClientForm(request.POST or None, instance=client)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, _("Изменения клиента сохранены"))
        return redirect("clients:detail", pk=client.pk)
    return render(request, "clients/form.html", {"form": form, "client": client})


MODE_ARCHIVE = "archive"
MODE_DISCARD = "discard"


@require_http_methods(["GET", "POST"])
def client_delete(request, pk):
    """Deletion dialog: what happens to the client's orders is chosen explicitly."""
    client = get_object_or_404(Client, pk=pk)
    counts = {
        row["status"]: row["n"]
        for row in client.orders.values("status").annotate(n=Count("pk"))
    }
    accepted = counts.get(Order.Status.ACCEPTED, 0)
    completed = counts.get(Order.Status.COMPLETED, 0)
    canceled = counts.get(Order.Status.CANCELED, 0)
    has_orders = bool(accepted + completed + canceled)
    archive_allowed = has_orders and accepted == 0
    # "Save to statistics" is preselected when possible; otherwise nothing is preselected and an
    # explicit choice is required (deleting orders without saving must never happen by default).
    default_mode = MODE_ARCHIVE if archive_allowed else None
    # The setting can fix the choice (only when every order is closed: otherwise only deletion
    # without saving is possible and the person confirms it explicitly, as before).
    fixed_mode = None
    if archive_allowed:
        fixed_mode = {"archive": MODE_ARCHIVE, "discard": MODE_DISCARD}.get(get_preferences().client_rule)
    mode_error = False

    if request.method == "POST":
        mode = (fixed_mode or request.POST.get("mode")) if has_orders else MODE_DISCARD
        if mode not in (MODE_ARCHIVE, MODE_DISCARD):
            mode_error = True
    if request.method == "POST" and not mode_error:
        try:
            result = delete_client(client, archive_orders=(mode == MODE_ARCHIVE))
        except ArchiveNotAllowedError:
            messages.error(
                request,
                _("Нельзя сохранить заказы в статистике, пока есть заказы «Принят». "
                  "Завершите или отмените их либо выберите удаление без сохранения."),
            )
            return redirect("clients:delete", pk=pk)
        except NotFoundError:
            messages.error(request, _("Клиент уже удалён"))
            return redirect("clients:list")
        if result.archived_orders:
            messages.success(
                request,
                _("Клиент удалён. Заказов перенесено в архив: %(n)d.") % {"n": result.archived_orders},
            )
        elif result.deleted_orders:
            messages.success(
                request,
                _("Клиент удалён вместе с заказами (%(n)d). В статистике они не сохранены.")
                % {"n": result.deleted_orders},
            )
        else:
            messages.success(request, _("Клиент удалён"))
        return redirect("clients:list")

    return render(
        request,
        "clients/delete.html",
        {
            "mode_error": mode_error,
            "orders_total": accepted + completed + canceled,
            "client": client,
            "accepted": accepted,
            "completed": completed,
            "canceled": canceled,
            "closed": completed + canceled,
            "has_orders": has_orders,
            "archive_allowed": archive_allowed,
            "default_mode": default_mode,
            "fixed_mode": fixed_mode,
        },
    )
