"""Form fields shared by several apps."""

from django import forms


class AmountField(forms.DecimalField):
    """A decimal amount typed by hand: the decimal comma and the decimal point both work.

    Django's localized decimal field accepts only the separator of the current language, so a
    person who types "12,50" while the interface is English (or "12.50" in some other setup) would
    get a confusing error.  Which mark an amount is SHOWN with is a setting (currency format);
    what may be TYPED does not depend on the language.  Spaces between groups of digits (also the
    non-breaking and thin ones that people copy from a printed price list) are ignored.
    """

    def to_python(self, value):
        if isinstance(value, str):
            for space in (" ", "\u00a0", "\u202f"):
                value = value.replace(space, "")
            value = value.replace(",", ".")
        return super().to_python(value)
