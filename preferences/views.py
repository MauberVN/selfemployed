from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import translation
from django.utils.translation import gettext as _
from django.views.decorators.http import require_http_methods

from accounts.views import render_form
from accounts import passphrase

from .forms import ChangePasswordForm, PreferencesForm
from .store import get_preferences


# The sections of the settings window, in the order of the column on the left:
# (key, title, icon). The first four are fields of one form, the last one holds the backup forms.
SECTIONS = [
    ("language", _("Язык"), "translate"),
    ("deletion", _("Удаление"), "trash"),
    ("currency", _("Валюта"), "cash-coin"),
    ("login", _("Вход"), "shield-lock"),
    ("backup", _("Резервная копия"), "hdd"),
]
SECTION_KEYS = [key for key, _title, _icon in SECTIONS]

# which section holds which field of the form (an error opens its section)
FIELD_SECTIONS = {
    "language": "language",
    "completed_order_rule": "deletion",
    "canceled_order_rule": "deletion",
    "client_rule": "deletion",
    "currency_choice": "currency",
    "currency_custom": "currency",
    "currency_position": "currency",
    "decimal_separator": "currency",
    "session_timeout_minutes": "login",
}


def _valid_section(value):
    return value if value in SECTION_KEYS else None


def render_settings(request, active=None, form=None, export_form=None, import_form=None, status=200):
    """The settings window: all sections on one page (also used by the backup views).

    ``active`` is the section that is open; the others are one click away (no page load).
    """
    from backup import codec
    from backup.forms import ExportForm, ImportForm

    prefs_form = form or PreferencesForm(instance=get_preferences())
    context = {
        "form": prefs_form,
        "sections": [(key, _(title), icon) for key, title, icon in SECTIONS],
        "active": _valid_section(active) or "language",
        "passphrase_set_at": passphrase.passphrase_set_at(),
        "export_form": export_form or ExportForm(prefix="export"),
        "import_form": import_form or ImportForm(prefix="import"),
        "counts": codec.current_counts(),
    }
    return render(request, "preferences/index.html", context, status=status)


@require_http_methods(["GET", "POST"])
def index(request):
    prefs = get_preferences()
    if request.method == "POST":
        form = PreferencesForm(request.POST, instance=prefs)
        posted_section = _valid_section(request.POST.get("section"))
        if form.is_valid():
            form.save()
            # The page that follows is shown in the new language, so the confirmation must be too.
            translation.activate(form.instance.language)
            messages.success(request, _("Настройки сохранены."))
            return redirect(f"{reverse('preferences:index')}?section={posted_section or 'language'}")
        # an error opens the section that holds the first wrong field
        wrong = next((FIELD_SECTIONS[name] for name in form.errors if name in FIELD_SECTIONS), None)
        return render_settings(request, active=wrong or posted_section, form=form)
    return render_settings(request, active=_valid_section(request.GET.get("section")))


@require_http_methods(["GET", "POST"])
def change_password(request):
    form = ChangePasswordForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)  # keep this session, end the others
        messages.success(request, _("Пароль изменён."))
        return redirect("preferences:index")
    return render_form(request, "preferences/password.html", {"form": form}, form)
