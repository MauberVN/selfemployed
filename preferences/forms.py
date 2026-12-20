import unicodedata

from django import forms
from django.contrib.auth import password_validation
from django.utils.translation import gettext_lazy as _

from accounts import passphrase, throttle
from accounts.forms import ThrottledForm

from .currency import PRESETS, PRESET_SIGNS
from .models import Preferences

CUSTOM = "custom"

TIMEOUT_CHOICES = [
    (5, _("5 минут")),
    (15, _("15 минут")),
    (30, _("30 минут")),
    (60, _("1 час")),
    (120, _("2 часа")),
    (240, _("4 часа")),
    (480, _("8 часов")),
    (0, _("Не выходить автоматически")),
]


def _pdf_font_supports(symbol: str) -> bool:
    """The price list is a PDF with its own font: a sign missing there would print as a box."""
    from reportlab.pdfbase import pdfmetrics

    from catalog.pricelist import FONT_REGULAR, register_fonts

    register_fonts()
    glyphs = pdfmetrics.getFont(FONT_REGULAR).face.charToGlyph
    return all(ord(char) in glyphs for char in symbol)


class PreferencesForm(forms.ModelForm):
    """The whole settings page except the password: one form, one button."""

    currency_choice = forms.ChoiceField(
        label=_("Валюта"),
        choices=[*PRESETS, (CUSTOM, _("Другой знак…"))],
        help_text=_("Это только подпись у сумм: уже введённые цены и суммы не пересчитываются."),
    )
    currency_custom = forms.CharField(
        label=_("Свой знак валюты"),
        required=False,
        max_length=6,
        help_text=_("Используется, если выше выбрано «Другой знак…». До 6 символов, без пробелов."),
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
            "completed_order_rule",
            "canceled_order_rule",
            "client_rule",
            "currency_position",
            "decimal_separator",
            "session_timeout_minutes",
        ]
        labels = {
            "language": _("Язык интерфейса"),
            "completed_order_rule": _("Заказ «Завершён»"),
            "canceled_order_rule": _("Заказ «Отменён»"),
            "client_rule": _("Клиент, все заказы которого завершены или отменены"),
            "currency_position": _("Положение знака"),
            "decimal_separator": _("Десятичный разделитель"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["language"].help_text = _(
            "Действует сразу после сохранения. Язык не связан с валютой и форматом чисел: "
            "их выбирают отдельно, в разделе «Валюта»."
        )
        symbol = self.instance.currency_symbol
        if not self.is_bound:
            if symbol in PRESET_SIGNS:
                self.initial["currency_choice"] = symbol
            else:
                self.initial["currency_choice"] = CUSTOM
                self.initial["currency_custom"] = symbol
        # a saved timeout that is not in the list (for example set in the database) stays valid
        current = self.instance.session_timeout_minutes
        if current not in dict(TIMEOUT_CHOICES):
            self.fields["session_timeout_minutes"].choices = [
                (current, _("%(n)s мин.") % {"n": current}),
                *TIMEOUT_CHOICES,
            ]

    def clean(self):
        cleaned = super().clean()
        choice = cleaned.get("currency_choice")
        if choice == CUSTOM:
            custom = (cleaned.get("currency_custom") or "").strip()
            if not custom:
                self.add_error("currency_custom", _("Введите знак валюты."))
            else:
                error = self._symbol_error(custom)
                if error:
                    self.add_error("currency_custom", error)
                else:
                    cleaned["currency_symbol"] = custom
        elif choice:
            cleaned["currency_symbol"] = choice
        return cleaned

    @staticmethod
    def _symbol_error(symbol: str):
        if any(char.isspace() for char in symbol):
            return _("В знаке валюты не должно быть пробелов.")
        allowed = all(
            char.isalpha() or unicodedata.category(char) == "Sc" or char == "." for char in symbol
        )
        if not allowed:
            return _("Знак валюты может состоять из букв, точки и денежных знаков ($, €, £ и т. п.).")
        if not _pdf_font_supports(symbol):
            return _("Этого знака нет в шрифте прайс-листа (PDF). Выберите другой знак.")
        return None

    def save(self, commit=True):
        self.instance.currency_symbol = self.cleaned_data["currency_symbol"]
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
        help_text=_("Не короче 8 символов, не только цифры, не из списка распространённых паролей."),
    )
    password2 = forms.CharField(
        label=_("Повторите новый пароль"),
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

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
            self.add_error("password2", _("Пароли не совпадают."))
        elif password1 == current:
            self.add_error("password1", _("Новый пароль совпадает с текущим."))
        elif passphrase.equals_password(password1):
            self.add_error("password1", _("Новый пароль не должен совпадать с кодовой фразой."))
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
                _("Текущий пароль указан неверно."),
            )
        return cleaned

    def save(self):
        self.user.set_password(self.cleaned_data["password1"])
        self.user.save(update_fields=["password"])
        return self.user
