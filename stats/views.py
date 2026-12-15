from django.shortcuts import render
from django.utils.translation import gettext as _


def index(request):
    """Placeholder: statistics are built in step 5."""
    return render(
        request,
        "core/coming_soon.html",
        {"title": _("Статистика"), "message": _("Раздел «Статистика» появится позже.")},
    )
