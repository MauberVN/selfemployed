from django import forms
from django.contrib.auth import authenticate, get_user_model, password_validation
from django.utils.translation import gettext_lazy as _

from .owner import OWNER_USERNAME, get_owner


class SetupForm(forms.Form):
    """First launch: the owner chooses a password."""

    password1 = forms.CharField(
        label=_("Пароль"),
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password", "autofocus": True}),
        help_text=_("Не короче 8 символов, не только цифры, не из списка распространённых паролей."),
    )
    password2 = forms.CharField(
        label=_("Повторите пароль"),
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def clean(self):
        cleaned = super().clean()
        password1 = cleaned.get("password1")
        password2 = cleaned.get("password2")
        if password1 and password2:
            if password1 != password2:
                self.add_error("password2", _("Пароли не совпадают."))
            else:
                user_model = get_user_model()
                try:
                    password_validation.validate_password(
                        password1, user_model(username=OWNER_USERNAME)
                    )
                except forms.ValidationError as error:
                    self.add_error("password1", error)
        return cleaned

    def save(self):
        user = get_user_model().objects.create_user(
            username=OWNER_USERNAME,
            password=self.cleaned_data["password1"],
            is_staff=True,
            is_superuser=True,
        )
        return user


class PasswordLoginForm(forms.Form):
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
            self.user = authenticate(self.request, username=owner.username, password=password)
            if self.user is None:
                self.add_error("password", _("Неверный пароль. Проверьте раскладку и попробуйте ещё раз."))
        return cleaned
