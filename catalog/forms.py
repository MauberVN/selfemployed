from datetime import timedelta

from django import forms
from django.core.validators import MaxValueValidator, MinValueValidator
from django.utils.translation import gettext_lazy as _

from core.forms import AmountField

from .models import Service


class ServiceForm(forms.ModelForm):
    # The duration is entered as days / hours / minutes and stored as one interval.
    days = forms.IntegerField(
        label=_("Дней"), min_value=0, max_value=3650, required=False, initial=0,
        widget=forms.NumberInput(attrs={"inputmode": "numeric", "autocomplete": "off"}),
    )
    hours = forms.IntegerField(
        label=_("Часов"), min_value=0, max_value=23, required=False, initial=0,
        widget=forms.NumberInput(attrs={"inputmode": "numeric", "autocomplete": "off"}),
    )
    minutes = forms.IntegerField(
        label=_("Минут"), min_value=0, max_value=59, required=False, initial=0,
        widget=forms.NumberInput(attrs={"inputmode": "numeric", "autocomplete": "off"}),
    )

    class Meta:
        model = Service
        fields = ["name", "price"]
        labels = {"name": _("Название"), "price": _("Цена за единицу")}
        widgets = {
            "name": forms.TextInput(attrs={"autocomplete": "off"}),
            "price": forms.TextInput(attrs={"inputmode": "decimal", "autocomplete": "off"}),
        }
        localized_fields = ("price",)
        field_classes = {"price": AmountField}
        error_messages = {"name": {"unique": _("Услуга с таким названием уже есть.")}}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            total = int(self.instance.estimated_duration.total_seconds() // 60)
            days, rest = divmod(total, 24 * 60)
            hours, minutes = divmod(rest, 60)
            self.initial.update({"days": days, "hours": hours, "minutes": minutes})
        self.fields["price"].widget.attrs.setdefault("aria-label", _("Цена за единицу"))

    def clean_name(self):
        return " ".join(self.cleaned_data["name"].split())

    def clean(self):
        cleaned = super().clean()
        if not any(name in self.errors for name in ("days", "hours", "minutes")):
            duration = timedelta(
                days=cleaned.get("days") or 0,
                hours=cleaned.get("hours") or 0,
                minutes=cleaned.get("minutes") or 0,
            )
            if duration <= timedelta(0):
                # a service without a duration cannot give an order a planned date
                message = forms.ValidationError(
                    _("Укажите продолжительность: не меньше одной минуты."), code="required"
                )
                for name in ("days", "hours", "minutes"):
                    self.add_error(name, message)
            else:
                cleaned["estimated_duration"] = duration
                self.instance.estimated_duration = duration
        return cleaned

    @property
    def duration_silent(self):
        """Nothing is filled in: the fields are only red."""
        errors = self.errors.as_data().get("days", [])
        return bool(errors) and all(error.code == "required" for error in errors)

    @property
    def duration_errors(self):
        """The errors of the three duration fields, each message once (they are shown as a group)."""
        messages = []
        for name in ("days", "hours", "minutes"):
            for message in self.errors.get(name, []):
                if message not in messages:
                    messages.append(message)
        return messages
