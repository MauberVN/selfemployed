from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, ProtectedError
from django.db.models.functions import Lower
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.http import require_http_methods, require_POST

from .forms import ServiceForm
from .models import Service

PAGE_SIZE = 25


def service_list(request):
    query = request.GET.get("q", "").strip()
    flt = request.GET.get("f", "all")
    services = Service.objects.annotate(used_in=Count("order_items"))
    if query:
        services = services.filter(name__icontains=query)
    if flt == "active":
        services = services.filter(is_active=True)
    elif flt == "inactive":
        services = services.filter(is_active=False)
    else:
        flt = "all"

    page = Paginator(services.order_by(Lower("name"), "pk"), PAGE_SIZE).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    query_string = params.urlencode()
    return render(
        request,
        "catalog/list.html",
        {
            "page_obj": page,
            "query": query,
            "filter": flt,
            "is_filtered": bool(query) or flt != "all",
            "query_string": f"{query_string}&" if query_string else "",
            "total_count": Service.objects.count(),
        },
    )


@require_http_methods(["GET", "POST"])
def service_create(request):
    form = ServiceForm(request.POST or None, initial={"is_active": True})
    if request.method == "POST" and form.is_valid():
        service = form.save()
        messages.success(request, _("Услуга добавлена: %(name)s.") % {"name": service.name})
        return redirect("catalog:list")
    return render(request, "catalog/form.html", {"form": form, "service": None})


@require_http_methods(["GET", "POST"])
def service_edit(request, pk):
    service = get_object_or_404(Service, pk=pk)
    form = ServiceForm(request.POST or None, instance=service)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, _("Изменения сохранены."))
        return redirect("catalog:list")
    return render(request, "catalog/form.html", {"form": form, "service": service})


@require_POST
def service_toggle_active(request, pk):
    service = get_object_or_404(Service, pk=pk)
    service.is_active = not service.is_active
    service.save(update_fields=["is_active"])
    if service.is_active:
        messages.success(request, _("Услуга «%(name)s» снова активна.") % {"name": service.name})
    else:
        messages.success(
            request,
            _("Услуга «%(name)s» неактивна: в новые заказы её добавить нельзя.") % {"name": service.name},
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
            messages.error(request, _("Услугу уже добавили в заказ. Сделайте её неактивной."))
            return redirect("catalog:delete", pk=pk)
        messages.success(request, _("Услуга удалена: %(name)s.") % {"name": service.name})
        return redirect("catalog:list")
    return render(request, "catalog/delete.html", {"service": service, "used_in": used_in})
