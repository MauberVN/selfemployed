"""Forms of the order pages: the order itself and the formset of its items."""

from django import forms
from django.db.models import Q
from django.db.models.functions import Lower
from django.forms import BaseFormSet, formset_factory
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from catalog.models import Service
from clients.fields import code_field, phone_widget, setup_phone
from clients.models import Client
from clients.phone import DEFAULT_CODE, InvalidPhoneError, normalize_phone
from core.forms import AmountField
from core.templatetags.ui import phone

from .services import ItemChange

# The date fields show and accept "dd.mm.yyyy hh:mm". On the page a styled window (a calendar and
# the time) opens over the field; without JavaScript the value can simply be typed.
DATETIME_FORMAT = "%d.%m.%Y %H:%M"
INPUT_FORMATS = [DATETIME_FORMAT, "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M"]


def _datetime_field(label):
    return forms.DateTimeField(
        label=label,
        required=False,
        input_formats=INPUT_FORMATS,
        widget=forms.DateTimeInput(
            attrs={
                "autocomplete": "off",
                "inputmode": "numeric",
                "placeholder": _("дд.мм.гггг чч:мм"),
                "data-datetime": "",
            },
            format=DATETIME_FORMAT,
        ),
    )


class ClientChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, client):
        """«Иван, +375 29 123-45-67» (just the phone when there is no name)."""
        if client.name:
            return f"{client.name}, {phone(client.phone)}"
        return phone(client.phone)


class OrderForm(forms.Form):
    """Client, description and dates of an order.

    On creation the client is picked from the list or a new one is typed in. Dates are optional:
    empty means "calculate" (accepted = now, planned = accepted + duration of the services).
    """

    client = ClientChoiceField(
        queryset=Client.objects.none(),
        required=False,
        empty_label=_("Новый клиент"),
        label=_("Клиент"),
    )
    new_code = code_field()
    new_phone = forms.CharField(label=_("Телефон"), required=False, max_length=40, widget=phone_widget())
    new_name = forms.CharField(
        label=_("Имя"), required=False, max_length=100,
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
    )
    description = forms.CharField(
        label=_("Описание"),
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    accepted_at = _datetime_field(_("Дата приёма"))
    planned_at = _datetime_field(_("Плановая дата"))
    completed_at = _datetime_field(_("Дата завершения"))
    canceled_at = _datetime_field(_("Дата отмены"))

    def __init__(self, *args, order=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.order = order
        self.existing_client = None
        self.fields["client"].queryset = Client.objects.order_by(Lower("name"), "phone")
        if order is not None:
            # editing: a new client can be typed in as well
            setup_phone(self, "new_code", "new_phone")
            if order.status != "completed":
                del self.fields["completed_at"]
            if order.status != "canceled":
                del self.fields["canceled_at"]
        else:
            del self.fields["completed_at"], self.fields["canceled_at"]
            setup_phone(self, "new_code", "new_phone")

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("client") and "client" not in self.errors:
            raw = (cleaned.get("new_phone") or "").strip()
            if not raw:
                self.add_error(
                    "new_phone",
                    forms.ValidationError(
                        _("Выберите клиента в списке или укажите телефон нового клиента"), code="required"
                    ),
                )
            else:
                try:
                    phone = normalize_phone(raw, cleaned.get("new_code") or DEFAULT_CODE)
                except InvalidPhoneError:
                    self.add_error("new_phone", _("Не похоже на номер"))
                else:
                    clash = Client.objects.filter(phone=phone).first()
                    if clash is not None:
                        self.existing_client = clash
                        self.add_error("new_phone", _("Клиент с таким номером уже есть"))
                    else:
                        cleaned["new_phone"] = phone
        self._check_dates(cleaned)
        return cleaned

    def _check_dates(self, cleaned):
        """No date of an order may be earlier than its acceptance: the fields concerned turn red."""
        stored = lambda name: getattr(self.order, name, None)
        accepted = cleaned.get("accepted_at") or stored("accepted_at") or timezone.now()
        accepted = accepted.replace(second=0, microsecond=0)
        wrong = []
        for name in ("planned_at", "completed_at", "canceled_at"):
            value = cleaned.get(name)
            # an untouched planned date follows the services: it is not checked
            if value is None and name != "planned_at":
                value = stored(name) if name in self.fields else None
            if value is not None and value.replace(second=0, microsecond=0) < accepted:
                wrong.append(name)
        if wrong:
            self.mark_dates(["accepted_at", *wrong])

    def mark_dates(self, names=("accepted_at", "planned_at", "completed_at", "canceled_at")):
        """Turn date fields red; the text is only for screen readers (see includes/errors.html)."""
        for name in names:
            if name in self.fields and name not in self.errors:
                self.add_error(name, _("Дата раньше даты приёма"))

    def new_client(self):
        """An unsaved Client built from the 'new client' fields, or None if a client was chosen."""
        if self.cleaned_data.get("client"):
            return None
        return Client(phone=self.cleaned_data["new_phone"], name=" ".join(self.cleaned_data.get("new_name", "").split()))


class ServiceSelect(forms.Select):
    """A select whose options carry the current price (the page copies it into the price field)."""

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex=subindex, attrs=attrs)
        instance = getattr(value, "instance", None)
        if instance is not None:
            option["attrs"]["data-price"] = str(instance.price)
            # seconds: the page shows the planned date before the order is saved
            option["attrs"]["data-duration"] = int(instance.estimated_duration.total_seconds())
        return option


class OrderItemForm(forms.Form):
    item_id = forms.IntegerField(required=False, widget=forms.HiddenInput)
    service = forms.ModelChoiceField(
        queryset=Service.objects.none(),
        label=_("Услуга"),
        empty_label=_("Выберите услугу"),
        widget=ServiceSelect,
    )
    quantity = forms.IntegerField(
        label=_("Количество"),
        min_value=1,
        max_value=1_000_000,
        # "no-spin": the little up/down arrows of the number field are hidden
        widget=forms.NumberInput(attrs={"inputmode": "numeric", "autocomplete": "off", "class": "no-spin"}),
    )
    unit_price = AmountField(
        label=_("Цена за единицу"),
        required=False,
        min_value=0,
        max_digits=12,
        decimal_places=2,
        localize=True,
        widget=forms.TextInput(attrs={"inputmode": "decimal", "autocomplete": "off"}),
        help_text=_("Пусто: цена услуги"),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        own = self.initial.get("service")
        own_pk = getattr(own, "pk", own)
        condition = Q(is_active=True) | Q(pk=own_pk) if own_pk else Q(is_active=True)
        self.fields["service"].queryset = Service.objects.filter(condition).order_by(Lower("name"))
        self.fields["quantity"].widget.attrs.setdefault("min", 1)


class BaseOrderItemFormSet(BaseFormSet):
    def add_fields(self, form, index):
        super().add_fields(form, index)
        if "DELETE" in form.fields:
            # a saved line is removed with the "Убрать" button: the page sets this hidden flag
            form.fields["DELETE"].widget = forms.HiddenInput()

    def clean(self):
        super().clean()
        if any(self.errors):
            return
        # A line that is on the page but not filled in: its fields turn red.  A line that was
        # removed on the page is not sent at all (a gap in the numbering) and is not an error.
        blank = [
            form for form in self.forms
            if not form.cleaned_data and form.add_prefix("service") in self.data
            and not self._should_delete_form(form)
        ]
        if blank:
            for form in blank:
                for name in ("service", "quantity"):
                    form.add_error(
                        name, forms.ValidationError(form.fields[name].error_messages["required"], code="required")
                    )
            return
        services = []
        for form in self.forms:
            data = form.cleaned_data
            if not data or data.get("DELETE") or "service" not in data:
                continue
            services.append(data["service"].pk)
        if not services:
            raise forms.ValidationError(_("Добавьте в заказ хотя бы одну услугу"))
        if len(set(services)) != len(services):
            raise forms.ValidationError(_("Одна услуга указана в заказе несколько раз"))

    def changes(self):
        """The lines as ItemChange objects for orders.services.update_order."""
        result = []
        for form in self.forms:
            data = form.cleaned_data
            if not data:
                continue
            if data.get("DELETE") and data.get("item_id"):
                # a removed line is removed even if the rest of its fields is not valid
                result.append(
                    ItemChange(
                        service=data.get("service"),
                        quantity=data.get("quantity") or 1,
                        item_id=data["item_id"],
                        delete=True,
                    )
                )
                continue
            if "service" not in data:
                continue
            result.append(
                ItemChange(
                    service=data["service"],
                    quantity=data["quantity"],
                    unit_price=data.get("unit_price"),
                    item_id=data.get("item_id"),
                    delete=bool(data.get("DELETE")),
                )
            )
        return result


# A new order starts with one empty line; an order that is edited starts with its own lines only
# (a new line is added with the button).
OrderItemFormSet = formset_factory(
    OrderItemForm, formset=BaseOrderItemFormSet, extra=1, can_delete=True, can_delete_extra=False
)
OrderItemEditFormSet = formset_factory(
    OrderItemForm, formset=BaseOrderItemFormSet, extra=0, can_delete=True, can_delete_extra=False
)
