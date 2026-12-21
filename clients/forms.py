from django import forms
from django.utils.translation import gettext_lazy as _

from .fields import code_field, phone_widget, remember_code, setup_phone
from .models import Client
from .phone import DEFAULT_CODE, InvalidPhoneError, apply_template, normalize_phone, split_phone


class ClientForm(forms.ModelForm):
    phone_code = code_field()
    phone = forms.CharField(label=_("Телефон"), max_length=40, widget=phone_widget())

    class Meta:
        model = Client
        fields = ["phone", "name"]
        labels = {"name": _("Имя")}
        widgets = {"name": forms.TextInput(attrs={"autocomplete": "off"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.existing_client = None
        parts = split_phone(self.instance.phone or "")
        if parts:
            self.initial["phone"] = apply_template(*parts)
        setup_phone(self, "phone_code", "phone", parts[0] if parts else None)

    def clean_phone(self):
        try:
            phone = normalize_phone(self.cleaned_data["phone"], self.cleaned_data.get("phone_code") or DEFAULT_CODE)
        except InvalidPhoneError:
            raise forms.ValidationError(
                _("Не похоже на номер.")
            ) from None
        clash = Client.objects.filter(phone=phone).exclude(pk=self.instance.pk).first()
        if clash is not None:
            self.existing_client = clash
            raise forms.ValidationError(_("Клиент с таким номером уже есть."))
        return phone

    def clean_name(self):
        return " ".join(self.cleaned_data.get("name", "").split())

    def save(self, commit=True):
        client = super().save(commit=commit)
        remember_code(split_phone(client.phone)[0])
        return client
