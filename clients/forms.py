from django import forms
from django.utils.translation import gettext_lazy as _

from .models import Client
from .phone import InvalidPhoneError, normalize_phone


class ClientForm(forms.ModelForm):
    phone = forms.CharField(
        label=_("Телефон"),
        max_length=40,
        widget=forms.TextInput(
            attrs={"type": "tel", "autocomplete": "off", "placeholder": "+375 29 123-45-67…"}
        ),
        help_text=_("Можно в любом виде: +375 29 123-45-67, 8 029 123-45-67."),
    )

    class Meta:
        model = Client
        fields = ["phone", "name"]
        labels = {"name": _("Имя")}
        widgets = {"name": forms.TextInput(attrs={"autocomplete": "off"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.existing_client = None

    def clean_phone(self):
        try:
            phone = normalize_phone(self.cleaned_data["phone"])
        except InvalidPhoneError:
            raise forms.ValidationError(
                _("Не похоже на номер. Пример: +375 29 123-45-67.")
            ) from None
        clash = Client.objects.filter(phone=phone).exclude(pk=self.instance.pk).first()
        if clash is not None:
            self.existing_client = clash
            raise forms.ValidationError(_("Клиент с таким номером уже есть."))
        return phone

    def clean_name(self):
        return " ".join(self.cleaned_data.get("name", "").split())
