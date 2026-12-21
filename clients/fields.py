"""The "country code" list and the phone input that follows its template (static/js/phone-mask.js)."""

from django import forms
from django.utils.translation import gettext_lazy as _

from preferences.store import get_preferences

from .phone import COUNTRIES


class CodeSelect(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex=subindex, attrs=attrs)
        option["attrs"]["data-template"] = COUNTRIES[value][1]
        return option


def code_field():
    return forms.ChoiceField(
        label=_("Код страны"),
        required=False,
        choices=[(code, f"+{code}") for code in COUNTRIES],
        widget=CodeSelect(attrs={"data-phone-code": ""}),
    )


def phone_widget():
    return forms.TextInput(attrs={"type": "tel", "autocomplete": "off", "data-phone": ""})


def setup_phone(form, code_name, phone_name, code=None):
    """Preselect the code (the one of the number, else the last chosen) and set the placeholder."""
    code = code or get_preferences().phone_code
    form.initial[code_name] = code
    chosen = form.data.get(form.add_prefix(code_name)) if form.is_bound else code
    template = COUNTRIES.get(chosen, COUNTRIES[code])[1]
    form.fields[phone_name].widget.attrs["placeholder"] = template


def remember_code(code):
    prefs = get_preferences()
    if code and code != prefs.phone_code:
        prefs.phone_code = code
        prefs.save(update_fields=["phone_code"])
