from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import translation
from django.utils.translation import gettext as _
from django.views.decorators.http import require_http_methods

from accounts import passphrase
from accounts.forms import PassphraseForm

from .forms import ChangePasswordForm, PreferencesForm
from .store import get_preferences


# The sections of the settings window, in the order of the column on the left:
# (key, title, icon). The first four are fields of one form, the last one holds the backup forms.
SECTIONS = [
    ("general", _("Общие"), "sliders"),
    ("deletion", _("Удаление"), "trash"),
    ("login", _("Безопасность"), "shield-lock"),
    ("backup", _("Резервная копия"), "hdd"),
]
SECTION_KEYS = [key for key, _title, _icon in SECTIONS]

# which section holds which field of the form (an error opens its section)
FIELD_SECTIONS = {
    "language": "general",
    "theme": "general",
    "completed_order_rule": "deletion",
    "canceled_order_rule": "deletion",
    "client_rule": "deletion",
    "currency_choice": "general",
    "currency_position": "general",
    "decimal_separator": "general",
    "session_timeout_minutes": "login",
}


def _valid_section(value):
    return value if value in SECTION_KEYS else None


PASSWORD_PREFIX = "pw"
PHRASE_PREFIX = "phrase"


def render_settings(
    request,
    active=None,
    form=None,
    import_form=None,
    password_form=None,
    passphrase_form=None,
    status=200,
):
    """The settings window: all sections on one page (also used by the backup views).

    ``active`` is the section that is open; the others are one click away (no page load).
    """
    from backup import codec
    from backup.forms import ImportForm

    prefs_form = form or PreferencesForm(instance=get_preferences())
    context = {
        "form": prefs_form,
        "sections": [(key, _(title), icon) for key, title, icon in SECTIONS],
        "active": _valid_section(active) or "general",
        "passphrase_set_at": passphrase.passphrase_set_at(),
        "password_form": password_form
        or ChangePasswordForm(request.user, prefix=PASSWORD_PREFIX, autofocus=False),
        "passphrase_form": passphrase_form
        or PassphraseForm(request.user, prefix=PHRASE_PREFIX, autofocus=False),
        "import_form": import_form or ImportForm(prefix="import"),
        "counts": codec.current_counts(),
    }
    return render(request, "preferences/index.html", context, status=status)


@require_http_methods(["GET", "POST"])
def index(request):
    prefs = get_preferences()
    if request.method == "POST":
        form = PreferencesForm(request.POST, instance=prefs)
        # the window saves every change at once, in the background (static/js/settings-tabs.js)
        if request.headers.get("X-Requested-With") == "fetch":
            if form.is_valid():
                form.save()
                return HttpResponse(status=204)
            return HttpResponse(status=400)
        posted_section = _valid_section(request.POST.get("section"))
        if form.is_valid():
            form.save()
            # The page that follows is shown in the new language, so the confirmation must be too.
            translation.activate(form.instance.language)
            messages.success(request, _("Изменения настроек сохранены"))
            return redirect(f"{reverse('preferences:index')}?section={posted_section or 'general'}")
        # an error opens the section that holds the first wrong field
        wrong = next((FIELD_SECTIONS[name] for name in form.errors if name in FIELD_SECTIONS), None)
        return render_settings(request, active=wrong or posted_section, form=form)
    return render_settings(request, active=_valid_section(request.GET.get("section")))


def _locked(response_form, response):
    """429 and ``Retry-After`` while the attempt limiter refuses (see accounts.views.render_form)."""
    locked_for = getattr(response_form, "locked_for", 0)
    if locked_for:
        response.status_code = 429
        response["Retry-After"] = str(locked_for)
    return response


@require_http_methods(["GET", "POST"])
def change_password(request):
    """The password form of the "Вход" section; the section is the only page it has."""
    if request.method == "POST":
        form = ChangePasswordForm(request.user, request.POST, prefix=PASSWORD_PREFIX, autofocus=False)
        if form.is_valid():
            user = form.save()
            update_session_auth_hash(request, user)  # keep this session, end the others
            messages.success(request, _("Пароль изменён"))
            return redirect(f"{reverse('preferences:index')}?section=login")
        return _locked(form, render_settings(request, active="login", password_form=form))
    return redirect(f"{reverse('preferences:index')}?section=login")


@require_http_methods(["GET", "POST"])
def change_passphrase(request):
    """The code phrase form of the "Вход" section."""
    if request.method == "POST":
        form = PassphraseForm(request.user, request.POST, prefix=PHRASE_PREFIX, autofocus=False)
        if form.is_valid():
            form.save()
            messages.success(request, _("Кодовая фраза сохранена"))
            return redirect(f"{reverse('preferences:index')}?section=login")
        return _locked(form, render_settings(request, active="login", passphrase_form=form))
    return redirect(f"{reverse('preferences:index')}?section=login")
