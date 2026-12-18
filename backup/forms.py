from django import forms
from django.utils.translation import gettext_lazy as _

from .codec import MAX_ARCHIVE_BYTES

MIN_PASSWORD_LENGTH = 8


class ExportForm(forms.Form):
    password = forms.CharField(
        label=_("Пароль архива"),
        required=False,
        min_length=MIN_PASSWORD_LENGTH,
        strip=False,
        widget=forms.PasswordInput(render_value=False, attrs={"autocomplete": "new-password"}),
        help_text=_("Если оставить пустым, архив не шифруется. Не короче 8 символов."),
        error_messages={
            "min_length": _("Пароль архива — не короче %(limit_value)d символов (сейчас %(show_value)d).")
        },
    )
    password_confirm = forms.CharField(
        label=_("Повторите пароль"),
        required=False,
        strip=False,
        widget=forms.PasswordInput(render_value=False, attrs={"autocomplete": "new-password"}),
    )

    def clean(self):
        cleaned = super().clean()
        password = cleaned.get("password") or ""
        confirm = cleaned.get("password_confirm") or ""
        if "password" not in self.errors and password != confirm:
            self.add_error("password_confirm", _("Пароли не совпадают."))
        return cleaned


class ImportForm(forms.Form):
    file = forms.FileField(
        label=_("Файл резервной копии"),
        help_text=_("Архив ZIP, сохранённый этим приложением."),
        error_messages={"required": _("Выберите файл резервной копии.")},
        widget=forms.ClearableFileInput(attrs={"accept": ".zip,application/zip"}),
    )
    password = forms.CharField(
        label=_("Пароль архива"),
        required=False,
        strip=False,
        widget=forms.PasswordInput(render_value=False, attrs={"autocomplete": "off"}),
        help_text=_("Нужен только для зашифрованного архива."),
    )
    confirm = forms.BooleanField(
        label=_(
            "Я понимаю: все текущие клиенты, услуги, заказы и архив будут удалены "
            "и заменены данными из файла."
        ),
        error_messages={"required": _("Подтвердите замену данных.")},
    )

    def clean_file(self):
        upload = self.cleaned_data["file"]
        if upload.size > MAX_ARCHIVE_BYTES:
            raise forms.ValidationError(
                _("Файл слишком большой (не больше %(mb)d МБ)."),
                params={"mb": MAX_ARCHIVE_BYTES // (1024 * 1024)},
            )
        return upload
