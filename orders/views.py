from django.shortcuts import render
from django.utils.translation import gettext as _


def index(request):
    """Placeholder: the orders list is built in step 4."""
    return render(
        request,
        "core/coming_soon.html",
        {"title": _("Заказы"), "message": _("Раздел «Заказы» появится на следующем шаге.")},
    )
