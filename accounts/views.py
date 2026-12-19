import time

from django.contrib import messages
from django.conf import settings
from django.contrib.auth import get_user_model, login, logout
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme, urlencode
from django.utils.translation import gettext as _
from django.views.decorators.http import require_http_methods, require_POST

from . import passphrase, throttle
from .forms import PasswordLoginForm, PassphraseForm, RecoveryForm, SetupForm, SetupPassphraseForm
from preferences.store import get_preferences

from .owner import OWNER_USERNAME, get_owner, owner_exists

# First-launch wizard: between the two steps the session keeps ONLY the hash of the password.
SETUP_KEY = "setup_password"
SETUP_TTL_SECONDS = 30 * 60


def render_form(request, template, context, form=None):
    """Render a form page; 429 (and ``Retry-After``) while the attempt limiter refuses."""
    locked_for = getattr(form, "locked_for", 0)
    response = render(request, template, context, status=429 if locked_for else 200)
    if locked_for:
        response["Retry-After"] = str(locked_for)
    return response


@require_http_methods(["GET", "POST"])
def setup(request):
    """First launch, step 1 of 2: the password.  Only available while there is no user."""
    if owner_exists():
        return redirect("accounts:login")
    form = SetupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        request.session[SETUP_KEY] = {"hash": form.password_hash(), "at": time.time()}
        return redirect("accounts:setup_passphrase")
    return render(request, "accounts/setup.html", {"form": form, "owner_username": OWNER_USERNAME})


@require_POST
def setup_language(request):
    """First launch only: choose the interface language before the account exists.

    Nobody is logged in yet, so this is allowed only while there is no user; later the language
    is changed in the settings.  The choice is stored in the settings row (one source of truth).
    """
    if owner_exists():
        return redirect("accounts:login")
    language = request.POST.get("language")
    if language in dict(settings.LANGUAGES):
        prefs = get_preferences()
        prefs.language = language
        prefs.save(update_fields=["language"])
    back = request.POST.get("next")
    wizard_pages = {reverse("accounts:setup"), reverse("accounts:setup_passphrase")}
    return redirect(back if back in wizard_pages else "accounts:setup")


@require_http_methods(["GET", "POST"])
def setup_passphrase(request):
    """First launch, step 2 of 2: the code phrase.  The account is created only here."""
    if owner_exists():
        return redirect("accounts:login")
    data = request.session.get(SETUP_KEY)
    if not data or time.time() - data.get("at", 0) > SETUP_TTL_SECONDS:
        request.session.pop(SETUP_KEY, None)
        return redirect("accounts:setup")
    form = SetupPassphraseForm(data["hash"], request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            if owner_exists():  # somebody finished the wizard in another window
                return redirect("accounts:login")
            user = get_user_model()(
                username=OWNER_USERNAME, password=data["hash"], is_staff=True, is_superuser=True
            )
            user.save()
            passphrase.set_passphrase(form.cleaned_data["phrase1"])
        request.session.pop(SETUP_KEY, None)
        login(request, user)
        messages.success(request, _("Пароль и кодовая фраза заданы. Добро пожаловать!"))
        return redirect("orders:index")
    return render(request, "accounts/setup_passphrase.html", {"form": form})


@require_http_methods(["GET", "POST"])
def login_view(request):
    if not owner_exists():
        return redirect("accounts:setup")
    if request.user.is_authenticated:
        return redirect("orders:index")
    form = PasswordLoginForm(request, request.POST or None)
    if request.method == "POST" and form.is_valid():
        login(request, form.user)
        target = _safe_next(request)
        if not passphrase.has_passphrase():
            # An account from before the code phrase existed (or after "changepassword"): the
            # phrase is required once, right now.
            request.session[passphrase.PENDING_KEY] = True
            return redirect(_passphrase_url(target))
        return redirect(target)
    owner = get_owner()
    context = {"form": form, "next": request.GET.get("next", ""), "owner_username": owner.username}
    if request.method == "GET":
        left = throttle.seconds_left(throttle.LOGIN)
        context["wait"] = throttle.format_wait(left) if left else ""
    return render_form(request, "accounts/login.html", context, form)


@require_http_methods(["GET", "POST"])
def forgot_password(request):
    """\"Forgot password?\": the code phrase and a new password."""
    if not owner_exists():
        return redirect("accounts:setup")
    if request.user.is_authenticated:
        return redirect("preferences:password")
    owner = get_owner()
    if not passphrase.has_passphrase():
        return render(request, "accounts/forgot.html", {"form": None, "no_phrase": True})
    form = RecoveryForm(owner, request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = form.save()
        login(request, user)
        messages.success(request, _("Пароль изменён, вы вошли в приложение."))
        # the phrase was just typed: offer a new one (not required)
        return redirect(f"{reverse('preferences:passphrase')}?after=recovery")
    return render_form(request, "accounts/forgot.html", {"form": form, "no_phrase": False}, form)


@require_http_methods(["GET", "POST"])
def set_passphrase(request):
    """Set or change the code phrase (``/settings/passphrase/``).

    Two cases.  Forced: the login found no phrase (session flag); the password was typed a moment
    ago, so it is not asked again and the page has no navigation.  Normal: from the settings, the
    current password is asked.
    """
    forced = bool(request.session.get(passphrase.PENDING_KEY))
    form = PassphraseForm(request.user, request.POST or None, require_password=not forced)
    if request.method == "POST" and form.is_valid():
        form.save()
        request.session.pop(passphrase.PENDING_KEY, None)
        messages.success(request, _("Кодовая фраза сохранена."))
        return redirect(_safe_next(request) if forced else "preferences:index")
    context = {
        "form": form,
        "next": request.POST.get("next") or request.GET.get("next", ""),
        "has_phrase": passphrase.has_passphrase(),
        "after_recovery": request.GET.get("after") == "recovery",
    }
    template = "accounts/passphrase_forced.html" if forced else "accounts/passphrase.html"
    return render_form(request, template, context, form)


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


def _passphrase_url(target: str) -> str:
    url = reverse("preferences:passphrase")
    return f"{url}?{urlencode({'next': target})}" if target != reverse("orders:index") else url
