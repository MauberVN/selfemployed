from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, F, ProtectedError
from django.db.models.functions import Lower
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import content_disposition_header, url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.utils.translation import pgettext
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from core.dialog import dialog_only

from .forms import ServiceForm
from .models import Service
from .pricelist import render_price_list

PAGE_SIZE = 25


def service_list(request):
    query = request.GET.get("q", "").strip()
    states = [value for value in ("active", "inactive") if value in request.GET.getlist("f")]
    sort = request.GET.get("sort", "name")
    fields = {"name": Lower("name"), "price": F("price"), "duration": F("estimated_duration"), "used": F("used_in")}
    if sort.lstrip("-") not in fields:
        sort = "name"
    column = fields[sort.lstrip("-")]
    services = Service.objects.annotate(used_in=Count("order_items"))
    if query:
        services = services.filter(name__icontains=query)
    if len(states) == 2:
        states = []  # everything ticked is no filter
    if states:
        services = services.filter(is_active=states[0] == "active")

    page = Paginator(services.order_by(column.desc() if sort.startswith("-") else column.asc(), "pk"), PAGE_SIZE).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    query_string = params.urlencode()
    return render(
        request,
        "catalog/list.html",
        {
            "page_obj": page,
            "query": query,
            "states": states,
            "state_choices": [("active", _("Активна")), ("inactive", _("Неактивна"))],
            "sort": sort,
            "is_filtered": bool(query or states),
            "can_reset": bool(query or states) or sort != "name",
            "query_string": f"{query_string}&" if query_string else "",
            "total_count": Service.objects.count(),
            "has_active": Service.objects.filter(is_active=True).exists(),
        },
    )


@require_http_methods(["GET", "POST"])
@dialog_only
def service_create(request):
    form = ServiceForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        service = form.save()
        messages.success(request, _("Услуга добавлена"))
        return redirect("catalog:list")
    return render(request, "catalog/form.html", {"form": form, "service": None})


@require_http_methods(["GET", "POST"])
@dialog_only
def service_edit(request, pk):
    service = get_object_or_404(Service, pk=pk)
    form = ServiceForm(request.POST or None, instance=service)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, _("Изменения услуги сохранены"))
        return redirect("catalog:list")
    # a used service can only be made inactive; an inactive one leaves nothing to delete
    locked = not service.is_active and service.order_items.exists()
    return render(request, "catalog/form.html", {"form": form, "service": service, "delete_locked": locked})


@require_POST
def service_toggle_active(request, pk):
    service = get_object_or_404(Service, pk=pk)
    service.is_active = not service.is_active
    service.save(update_fields=["is_active"])
    if service.is_active:
        messages.success(request, _("Услуга «%(name)s» снова активна") % {"name": service.name})
    else:
        messages.success(
            request,
            _("Услуга «%(name)s» стала неактивна") % {"name": service.name},
        )
    target = request.POST.get("next", "")
    if target and url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(target)
    return redirect("catalog:list")


@require_http_methods(["GET", "POST"])
def service_delete(request, pk):
    service = get_object_or_404(Service, pk=pk)
    used_in = service.order_items.count()
    if request.method == "POST" and not used_in:
        try:
            service.delete()
        except ProtectedError:
            messages.error(request, _("Услуга присутствует в заказах. Её можно только сделать неактивной"))
            return redirect("catalog:delete", pk=pk)
        messages.success(request, _("Услуга «%(name)s» удалена") % {"name": service.name})
        return redirect("catalog:list")
    return render(request, "catalog/delete.html", {"service": service, "used_in": used_in})


@require_GET
def service_price_list(request):
    """The price list as a PDF: the active services, by name. Nothing to print without them."""
    services = list(Service.objects.filter(is_active=True).order_by(Lower("name"), "pk"))
    if not services:
        messages.warning(
            request,
            _("Прайс-лист пуст: нет активных услуг"),
        )
        return redirect("catalog:list")
    today = timezone.localdate()
    response = HttpResponse(render_price_list(services, today), content_type="application/pdf")
    file_title = pgettext("имя файла", "Прайс-лист")
    response["Content-Disposition"] = content_disposition_header(
        as_attachment=True, filename=f"{file_title}-{today:%Y-%m-%d}.pdf"
    )
    return response
