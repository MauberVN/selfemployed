"""Currencies offered in the settings and the formatting of amounts."""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.utils.translation import gettext_lazy as _

NBSP = "\u00a0"

# (sign, label). The sign is what is printed next to an amount; the choice never converts amounts.
PRESETS = [
    ("Br", _("Br — белорусский рубль")),
    ("₽", _("₽ — российский рубль")),
    ("₴", _("₴ — украинская гривна")),
    ("$", _("$ — доллар")),
    ("€", _("€ — евро")),
    ("zł", _("zł — польский злотый")),
]
PRESET_SIGNS = [sign for sign, _label in PRESETS]
# the choice "no sign": the amount is shown as a plain number
NO_SIGN = "none"


def format_amount(value, symbol: str, position: str, separator: str) -> str:
    """1250 -> "1 250,00 Br" (or "Br 1 250.00"): non-breaking spaces, sign next to the sum."""
    if value is None or value == "":
        return "—"
    try:
        amount = Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError):
        return "—"
    sign = "−" if amount < 0 else ""
    whole, _dot, cents = f"{abs(amount):.2f}".partition(".")
    groups = []
    while whole:
        groups.insert(0, whole[-3:])
        whole = whole[:-3]
    mark = "," if separator == "comma" else "."
    number = f"{NBSP.join(groups)}{mark}{cents}"
    if not symbol:
        return f"{sign}{number}"
    if position == "before":
        return f"{sign}{symbol}{NBSP}{number}"
    return f"{sign}{number}{NBSP}{symbol}"
