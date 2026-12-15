from django.contrib import messages
from django.contrib.auth import login, logout
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.http import require_http_methods, require_POST

from .forms import PasswordLoginForm, SetupForm
from .owner import OWNER_USERNAME, get_owner, owner_exists


@require_http_methods(["GET", "POST"])
def setup(request):
    """First launch: set the password. Only available while there is no user."""
    if owner_exists():
        return redirect("accounts:login")
    form = SetupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, _("Пароль задан. Добро пожаловать!"))
        return redirect("orders:index")
    return render(request, "accounts/setup.html", {"form": form, "owner_username": OWNER_USERNAME})


@require_http_methods(["GET", "POST"])
def login_view(request):
    if not owner_exists():
        return redirect("accounts:setup")
    if request.user.is_authenticated:
        return redirect("orders:index")
    form = PasswordLoginForm(request, request.POST or None)
    if request.method == "POST" and form.is_valid():
        login(request, form.user)
        return redirect(_safe_next(request))
    owner = get_owner()
    return render(
        request,
        "accounts/login.html",
        {"form": form, "next": request.GET.get("next", ""), "owner_username": owner.username},
    )


@require_POST
def logout_view(request):
    logout(request)
    return redirect("accounts:login")


def _safe_next(request) -> str:
    target = request.POST.get("next") or request.GET.get("next") or ""
    allowed = url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    )
    return target if target and allowed else reverse("orders:index")
