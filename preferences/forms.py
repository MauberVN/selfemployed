from django import forms
from django.contrib.auth import password_validation
from django.utils.translation import gettext_lazy as _

from accounts import passphrase, throttle
from accounts.forms import ThrottledForm, mark_mismatch

from .currency import NO_SIGN, PRESETS, PRESET_SIGNS
from .models import Preferences

TIMEOUT_CHOICES = [
    (5, _("5 минут")),
    (15, _("15 минут")),
    (30, _("30 минут")),
    (60, _("1 час")),
    (120, _("2 часа")),
]


class CurrencySelect(forms.Select):
    """The closed list shows only the sign, the open one the sign with its description."""

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex=subindex, attrs=attrs)
        if value != NO_SIGN:
            option["attrs"]["data-short"] = value
        return option


class PreferencesForm(forms.ModelForm):
    """The settings except the password and the code phrase: one form, one button."""

    currency_choice = forms.ChoiceField(
        label=_("Валюта"),
        choices=[*PRESETS, (NO_SIGN, _("Без знака"))],
        widget=CurrencySelect,
    )
    session_timeout_minutes = forms.TypedChoiceField(
        label=_("Автоматический выход после бездействия"),
        choices=TIMEOUT_CHOICES,
        coerce=int,
    )

    class Meta:
        model = Preferences
        fields = [
            "language",
            "theme",
            "currency_position",
            "decimal_separator",
            "session_timeout_minutes",
        ]
        labels = {
            "language": _("Язык"),
            "theme": _("Тема"),
            "currency_position": _("Положение знака"),
            "decimal_separator": _("Десятичный разделитель"),
        }

    def clean_theme(self):
        # a request without the field leaves the theme as it is
        return self.cleaned_data.get("theme") or self.instance.theme

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["theme"].required = False
        symbol = self.instance.currency_symbol
        if symbol and symbol not in PRESET_SIGNS:
            # a sign that is not in the list (typed in an older version, or set in the database)
            # stays valid and selected
            self.fields["currency_choice"].choices = [
                (symbol, symbol),
                *self.fields["currency_choice"].choices,
            ]
        if not self.is_bound:
            self.initial["currency_choice"] = symbol if symbol else NO_SIGN
        # a saved timeout that is not in the list (for example set in the database) stays valid
        current = self.instance.session_timeout_minutes
        if current not in dict(TIMEOUT_CHOICES):
            self.fields["session_timeout_minutes"].choices = [
                (current, _("%(n)s мин.") % {"n": current}),
                *TIMEOUT_CHOICES,
            ]

    def save(self, commit=True):
        choice = self.cleaned_data["currency_choice"]
        self.instance.currency_symbol = "" if choice == NO_SIGN else choice
        return super().save(commit=commit)


class ChangePasswordForm(ThrottledForm):
    current_password = forms.CharField(
        label=_("Текущий пароль"),
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password", "autofocus": True}),
    )
    password1 = forms.CharField(
        label=_("Новый пароль"),
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    password2 = forms.CharField(
        label=_("Повторите новый пароль"),
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def __init__(self, user, *args, autofocus=True, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        if not autofocus:
            self.fields["current_password"].widget.attrs.pop("autofocus", None)

    def clean(self):
        cleaned = super().clean()
        current = cleaned.get("current_password")
        password1 = cleaned.get("password1")
        password2 = cleaned.get("password2")
        if not (current and password1 and password2):
            return cleaned
        # Problems with the new password are shown first and cost no attempt; the current
        # password is checked (and counted by the attempt limiter) only when the rest is fine.
        if password1 != password2:
            mark_mismatch(self, "password1", "password2", _("Пароли не совпадают"))
        elif password1 == current:
            self.add_error("password1", _("Новый пароль совпадает с текущим"))
        elif passphrase.equals_password(password1):
            self.add_error("password1", _("Новый пароль не должен совпадать с кодовой фразой"))
        else:
            try:
                password_validation.validate_password(password1, self.user)
            except forms.ValidationError as error:
                self.add_error("password1", error)
        if not self.errors:
            self.check_secret(
                throttle.LOGIN,
                lambda: self.user.check_password(current),
                "current_password",
                _("Текущий пароль указан неверно"),
            )
        return cleaned

    def save(self):
        self.user.set_password(self.cleaned_data["password1"])
        self.user.save(update_fields=["password"])
        return self.user
