from django import forms
from django.contrib.auth import authenticate, get_user_model, password_validation
from django.contrib.auth.hashers import make_password
from django.utils.translation import gettext_lazy as _

from . import passphrase, throttle
from .owner import OWNER_USERNAME, get_owner

# The requirements of a new password / phrase are shown as a list that changes while the person
# types (accounts/_rules.html and static/js/password-rules.js); the eye button that shows a secret
# is added to every password field by static/js/reveal-secret.js.


def passphrase_widget(**extra):
    # autocomplete="off": a password manager must not offer to generate or save a phrase
    attrs = {"autocomplete": "off", "spellcheck": "false", "autocapitalize": "none", **extra}
    return forms.PasswordInput(attrs=attrs)


def new_password_widget(**extra):
    return forms.PasswordInput(attrs={"autocomplete": "new-password", **extra})


def mark_mismatch(form, first, second, message):
    """Two fields that must be equal and are not: both turn red (no text under them)."""
    for name in (first, second):
        form.add_error(name, forms.ValidationError(message, code="mismatch"))


class ThrottledForm(forms.Form):
    """A form that checks a secret through the attempt limiter.

    ``locked_for`` is the number of seconds new attempts are refused (the view answers 429).
    """

    locked_for = 0

    def check_secret(self, channel, verify, field, wrong_text):
        """Run one guarded check; add the right error.  True if the secret is right."""
        try:
            throttle.attempt(channel, verify)
        except throttle.Locked as locked:
            self.locked_for = locked.seconds
            self.add_error(None, throttle.locked_message(locked.seconds))
            return False
        except throttle.Wrong as wrong:
            self.add_error(field, throttle.wrong_message(str(wrong_text), wrong.wait))
            return False
        return True


# ---- first launch: step 1 (password), step 2 (code phrase) ----


class SetupForm(forms.Form):
    """First launch, step 1: the owner chooses a password.

    Nothing is saved yet: the account appears after step 2, so there is no account without a
    code phrase.  The view keeps only the HASH of the password until then.
    """

    password1 = forms.CharField(
        label=_("Пароль"),
        strip=False,
        widget=new_password_widget(autofocus=True),
    )
    password2 = forms.CharField(
        label=_("Повторите пароль"),
        strip=False,
        widget=new_password_widget(),
    )

    def clean(self):
        cleaned = super().clean()
        password1 = cleaned.get("password1")
        password2 = cleaned.get("password2")
        if password1 and password2:
            if password1 != password2:
                mark_mismatch(self, "password1", "password2", _("Пароли не совпадают."))
            else:
                user_model = get_user_model()
                try:
                    password_validation.validate_password(
                        password1, user_model(username=OWNER_USERNAME)
                    )
                except forms.ValidationError as error:
                    self.add_error("password1", error)
        return cleaned

    def password_hash(self) -> str:
        return make_password(self.cleaned_data["password1"])


class PhrasePairForm(forms.Form):
    """Two fields (phrase and its repetition) with the common checks."""

    phrase1 = forms.CharField(
        label=_("Кодовая фраза"),
        strip=False,
        widget=passphrase_widget(),
    )
    phrase2 = forms.CharField(
        label=_("Повторите кодовую фразу"),
        strip=False,
        widget=passphrase_widget(),
    )

    # what the phrase must differ from: plain password, or only its hash
    password: str | None = None
    password_hash: str | None = None

    def clean(self):
        cleaned = super().clean()
        phrase1 = cleaned.get("phrase1")
        phrase2 = cleaned.get("phrase2")
        if phrase1 and phrase2:
            if passphrase.normalize(phrase1) != passphrase.normalize(phrase2):
                mark_mismatch(self, "phrase1", "phrase2", _("Фразы не совпадают."))
            else:
                try:
                    passphrase.validate(
                        phrase1, password=self.password, password_hash=self.password_hash
                    )
                except forms.ValidationError as error:
                    self.add_error("phrase1", error)
        return cleaned


class SetupPassphraseForm(PhrasePairForm):
    """First launch, step 2: the owner chooses a code phrase."""

    def __init__(self, password_hash, *args, **kwargs):
        self.password_hash = password_hash
        super().__init__(*args, **kwargs)
        self.fields["phrase1"].widget.attrs["autofocus"] = True


class PassphraseForm(ThrottledForm, PhrasePairForm):
    """Set or change the phrase.

    Normally the current password is asked again: someone at an unlocked computer must not be
    able to replace the phrase (it can reset the password).  Right after the login that demanded
    a phrase (``require_password=False``) the password was typed a moment ago.
    """

    current_password = forms.CharField(
        label=_("Текущий пароль"),
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )

    field_order = ["current_password", "phrase1", "phrase2"]

    def __init__(self, user, *args, require_password=True, autofocus=True, **kwargs):
        self.user = user
        self.require_password = require_password
        super().__init__(*args, **kwargs)
        if require_password:
            self.fields["current_password"].widget.attrs["autofocus"] = autofocus
        else:
            del self.fields["current_password"]
            self.fields["phrase1"].widget.attrs["autofocus"] = autofocus
        if not autofocus:
            for field in self.fields.values():
                field.widget.attrs.pop("autofocus", None)

    def clean(self):
        # what the phrase must differ from: the password just typed, or (right after login) the
        # stored hash of the password
        if self.require_password:
            self.password = self.cleaned_data.get("current_password")
        else:
            self.password_hash = self.user.password
        cleaned = super().clean()
        current = cleaned.get("current_password")
        # Problems of the phrase are shown first and cost no attempt; the password is checked
        # (and counted) only when everything else is fine.
        if self.require_password and current and not self.errors:
            self.check_secret(
                throttle.LOGIN,
                lambda: self.user.check_password(current),
                "current_password",
                _("Текущий пароль указан неверно."),
            )
        return cleaned

    def save(self):
        passphrase.set_passphrase(self.cleaned_data["phrase1"])


# ---- login ----


class PasswordLoginForm(ThrottledForm):
    """Login with a password only (there is a single account)."""

    password = forms.CharField(
        label=_("Пароль"),
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password", "autofocus": True}),
    )

    def __init__(self, request=None, *args, **kwargs):
        self.request = request
        self.user = None
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        password = cleaned.get("password")
        owner = get_owner()
        if password and owner is not None:
            self.check_secret(
                throttle.LOGIN,
                lambda: self._authenticate(owner, password),
                "password",
                _("Неверный пароль. Проверьте раскладку и попробуйте ещё раз."),
            )
        return cleaned

    def _authenticate(self, owner, password) -> bool:
        self.user = authenticate(self.request, username=owner.username, password=password)
        return self.user is not None


# ---- "Forgot password?" ----


class RecoveryForm(ThrottledForm):
    """The code phrase and a new password."""

    phrase = forms.CharField(
        label=_("Кодовая фраза"),
        strip=False,
        widget=passphrase_widget(autofocus=True),
    )
    password1 = forms.CharField(
        label=_("Новый пароль"),
        strip=False,
        widget=new_password_widget(),
    )
    password2 = forms.CharField(
        label=_("Повторите новый пароль"),
        strip=False,
        widget=new_password_widget(),
    )

    def __init__(self, owner, *args, **kwargs):
        self.owner = owner
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        phrase = cleaned.get("phrase")
        password1 = cleaned.get("password1")
        password2 = cleaned.get("password2")
        if not (phrase and password1 and password2):
            return cleaned
        # The new password is checked first: a typo there must not cost an attempt at the phrase.
        if password1 != password2:
            mark_mismatch(self, "password1", "password2", _("Пароли не совпадают."))
        else:
            try:
                password_validation.validate_password(password1, self.owner)
            except forms.ValidationError as error:
                self.add_error("password1", error)
            else:
                if passphrase.normalize(password1) == passphrase.normalize(phrase):
                    self.add_error("password1", _("Новый пароль не должен совпадать с кодовой фразой."))
        if self.errors:
            return cleaned
        self.check_secret(
            throttle.RECOVERY,
            lambda: passphrase.verify(phrase),
            "phrase",
            _("Кодовая фраза не подходит."),
        )
        return cleaned

    def save(self):
        self.owner.set_password(self.cleaned_data["password1"])
        self.owner.save(update_fields=["password"])
        throttle.reset(throttle.LOGIN)  # the owner is back: no pause left from the failed logins
        return self.owner
