from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.shortcuts import redirect, render
from django.utils import translation
from django.utils.translation import gettext as _
from django.views.decorators.http import require_http_methods

from accounts.views import render_form
from accounts import passphrase

from .forms import ChangePasswordForm, PreferencesForm
from .store import get_preferences


@require_http_methods(["GET", "POST"])
def index(request):
    prefs = get_preferences()
    form = PreferencesForm(request.POST or None, instance=prefs)
    if request.method == "POST" and form.is_valid():
        form.save()
        # The page that follows is shown in the new language, so the confirmation must be too.
        translation.activate(form.instance.language)
        messages.success(request, _("Настройки сохранены."))
        return redirect("preferences:index")
    context = {"form": form, "passphrase_set_at": passphrase.passphrase_set_at()}
    return render(request, "preferences/index.html", context)


@require_http_methods(["GET", "POST"])
def change_password(request):
    form = ChangePasswordForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)  # keep this session, end the others
        messages.success(request, _("Пароль изменён."))
        return redirect("preferences:index")
    return render_form(request, "preferences/password.html", {"form": form}, form)
