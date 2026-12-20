"""Template filters and tags shared by all pages (see docs/design.md).

Load with ``{% load ui %}``.
"""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django import template
from django.conf import settings
from django.forms import CheckboxInput, RadioSelect, Select, SelectMultiple
from django.templatetags.static import static
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.html import format_html
from django.utils.translation import get_language
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from orders.rules import has_no_deadline, is_overdue
from preferences.currency import NBSP, format_amount
from preferences.store import get_preferences

register = template.Library()

_STATUS_LABELS = {
    "accepted": gettext_lazy("Принят"),
    "completed": gettext_lazy("Завершён"),
    "canceled": gettext_lazy("Отменён"),
}


@register.filter
def money(value):
    """1250 -> "1 250,00 Br": the currency, its position and the decimal mark come from the settings."""
    prefs = get_preferences()
    return format_amount(value, prefs.currency_symbol, prefs.currency_position, prefs.decimal_separator)


@register.filter
def phone(value):
    """+375291234567 -> "+375 29 123-45-67"; anything unexpected is returned unchanged."""
    text = str(value or "")
    if len(text) == 13 and text.startswith("+375") and text[1:].isdigit():
        return f"+375{NBSP}{text[4:6]}{NBSP}{text[6:9]}-{text[9:11]}-{text[11:13]}"
    return text


@register.filter
def display_name(client):
    """The name of a client, or the formatted phone number when there is no name."""
    name = getattr(client, "name", "")
    return name or phone(getattr(client, "phone", ""))


@register.simple_tag
def decimal_mark():
    """The decimal mark of the settings ("," or "."): the chart formats its numbers with it."""
    return "," if get_preferences().decimal_separator == "comma" else "."


@register.simple_tag
def currency():
    """The currency sign shown next to amounts."""
    return get_preferences().currency_symbol


@register.filter
def duration(value):
    """timedelta -> "1 д 2 ч 30 мин"; zero or empty -> "—"."""
    if not value:
        return "—"
    total_minutes = int(value.total_seconds() // 60)
    days, rest = divmod(total_minutes, 24 * 60)
    hours, minutes = divmod(rest, 60)
    # the units are taken out of the f-strings so that the catalog extraction sees them
    day_unit, hour_unit, minute_unit = _("д"), _("ч"), _("мин")
    parts = []
    if days:
        parts.append(f"{days}{NBSP}{day_unit}")
    if hours:
        parts.append(f"{hours}{NBSP}{hour_unit}")
    if minutes:
        parts.append(f"{minutes}{NBSP}{minute_unit}")
    return " ".join(parts) or "—"


@register.filter
def percent(value):
    """0.875 -> "87,5 %" (Russian) or "87.5%" (English); the decimal mark is the one of the settings; no trailing ",0"; None -> "—"."""
    if value is None or value == "":
        return "—"
    try:
        share = (Decimal(value) * 100).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError):
        return "—"
    mark = "," if get_preferences().decimal_separator == "comma" else "."
    text = f"{share:.1f}".replace(".", mark)
    if text.endswith(f"{mark}0"):
        text = text[:-2]
    # Russian typography puts a non-breaking space before the percent sign, English does not.
    return f"{text}{NBSP}%" if get_language() == "ru" else f"{text}%"


@register.filter
def duration_avg(value):
    """An average duration for statistics: like `duration`, but a very short one is worded."""
    if value is None:
        return "—"
    if value.total_seconds() < 60:
        return _("меньше минуты")
    return duration(value)


@register.filter
def is_overdue_order(order):
    """True for an accepted order whose planned date has passed (the row is highlighted)."""
    return is_overdue(
        order.status, getattr(order, "accepted_at", None), getattr(order, "planned_at", None)
    )


@register.filter
def status_pill(order):
    """A coloured pill with the status of an order (the text always carries the meaning).

    The pill always shows the real status. "Просрочен" is not a status: it is an accepted order
    whose planned date has passed (the rule is in orders.rules), so such an order keeps the word
    "Принят" and gets the overdue colours, an icon and a hidden note for screen readers.
    Works for archived orders too.
    """
    status = order.status
    label = _STATUS_LABELS[status]
    if is_overdue_order(order):
        note = _("срок прошёл")
        return format_html(
            '<span class="status status-overdue" title="{note}">{icon}{label}'
            '<span class="visually-hidden"> — {note}</span></span>',
            note=note,
            icon=icon("exclamation-triangle-fill"),
            label=label,
        )
    return format_html('<span class="status status-{}">{}</span>', status, label)


@register.filter
def planned_display(order):
    """The planned date; without a deadline (planned = accepted) only the day, with a note."""
    local = timezone.localtime(order.planned_at)
    iso = local.isoformat()
    if not has_no_deadline(getattr(order, "accepted_at", None), order.planned_at):
        return format_html('<time datetime="{}">{}</time>', iso, date_format(local, "SHORT_DATETIME_FORMAT"))
    return format_html(
        '<time datetime="{}">{}</time> <span class="text-muted-se">({})</span>',
        iso,
        date_format(local, "SHORT_DATE_FORMAT"),
        _("без срока"),
    )


@register.simple_tag
def icon(name, extra_class=""):
    """Inline SVG icon from the local copy of Bootstrap Icons."""
    return format_html(
        '<svg class="bi {}" aria-hidden="true" focusable="false"><use href="{}#{}"></use></svg>',
        extra_class,
        static("vendor/bootstrap-icons/bootstrap-icons.svg"),
        name,
    )


@register.filter
def bs(bound_field):
    """Render a form widget with Bootstrap classes and accessible error attributes."""
    widget = bound_field.field.widget
    if isinstance(widget, CheckboxInput):
        css = "form-check-input"
    elif isinstance(widget, (Select, SelectMultiple)) and not isinstance(widget, RadioSelect):
        css = "form-select"
    else:
        css = "form-control"
    existing = widget.attrs.get("class", "")
    attrs = {"class": f"{existing} {css}".strip()}
    described_by = []
    if bound_field.help_text:
        described_by.append(f"{bound_field.auto_id}_help")
    if bound_field.errors:
        attrs["class"] += " is-invalid"
        attrs["aria-invalid"] = "true"
        described_by.append(f"{bound_field.auto_id}_error")
    if described_by:
        attrs["aria-describedby"] = " ".join(described_by)
    return bound_field.as_widget(attrs=attrs)
