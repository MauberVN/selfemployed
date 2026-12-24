"""The settings of the application: ONE row in the table ``preferences`` (``CHECK (id = 1)``).

A single row with typed columns (instead of a key-value table) keeps every setting checkable by
the database: the allowed values are enforced by CHECK constraints, not only by the form.
"""

from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from clients.phone import COUNTRIES, DEFAULT_CODE

# Session lifetime used when the settings row has not been read yet (see settings.py).
DEFAULT_TIMEOUT_MINUTES = 30


class Preferences(models.Model):
    class Rule(models.TextChoices):
        ASK = "ask", _("Спрашивать")
        ARCHIVE = "archive", _("Сохранять в архив")
        DISCARD = "discard", _("Удалять навсегда")

    class CurrencyPosition(models.TextChoices):
        AFTER = "after", _("После суммы")
        BEFORE = "before", _("Перед суммой")

    class DecimalSeparator(models.TextChoices):
        COMMA = "comma", _("Запятая")
        POINT = "point", _("Точка")

    class Language(models.TextChoices):
        # Names of languages are written in their own language and are never translated: a
        # person who cannot read the current language must still find theirs.
        RU = "ru", "Русский"
        EN = "en", "English"

    class Theme(models.TextChoices):
        LIGHT = "light", _("Светлая")
        DARK = "dark", _("Тёмная")

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)

    # What happens to the data when something is deleted (the table of situations).
    completed_order_rule = models.CharField(max_length=7, choices=Rule.choices, default=Rule.ASK)
    canceled_order_rule = models.CharField(max_length=7, choices=Rule.choices, default=Rule.ASK)
    client_rule = models.CharField(max_length=7, choices=Rule.choices, default=Rule.ASK)

    # Currency: only a label, no amounts are ever converted.
    currency_symbol = models.CharField(max_length=6, blank=True, default="Br")
    currency_position = models.CharField(
        max_length=6, choices=CurrencyPosition.choices, default=CurrencyPosition.AFTER
    )
    decimal_separator = models.CharField(
        max_length=5, choices=DecimalSeparator.choices, default=DecimalSeparator.COMMA
    )

    # The language of the interface (independent of the currency and number format above).
    language = models.CharField(max_length=2, choices=Language.choices, default=Language.RU)

    theme = models.CharField(max_length=5, choices=Theme.choices, default=Theme.LIGHT)

    # Automatic logout after this many minutes without activity; 0 = never.
    session_timeout_minutes = models.PositiveSmallIntegerField(default=DEFAULT_TIMEOUT_MINUTES)

    # The country code chosen last for a phone number: preselected in the next one.
    phone_code = models.CharField(max_length=3, default=DEFAULT_CODE)

    class Meta:
        db_table = "preferences"
        constraints = [
            models.CheckConstraint(condition=Q(id=1), name="preferences_single_row"),
            models.CheckConstraint(
                condition=Q(phone_code__in=list(COUNTRIES)), name="preferences_phone_code_valid"
            ),
            models.CheckConstraint(
                condition=Q(completed_order_rule__in=["ask", "archive", "discard"])
                & Q(canceled_order_rule__in=["ask", "archive", "discard"])
                & Q(client_rule__in=["ask", "archive", "discard"]),
                name="preferences_rules_valid",
            ),
            models.CheckConstraint(
                condition=Q(currency_position__in=["after", "before"])
                & Q(decimal_separator__in=["comma", "point"]),
                name="preferences_format_valid",
            ),
            models.CheckConstraint(
                condition=Q(currency_symbol__regex=r"^\S{0,6}$"), name="preferences_symbol_valid"
            ),
            models.CheckConstraint(
                condition=Q(language__in=["ru", "en"]), name="preferences_language_valid"
            ),
            models.CheckConstraint(
                condition=Q(theme__in=["light", "dark"]), name="preferences_theme_valid"
            ),
            models.CheckConstraint(
                condition=Q(session_timeout_minutes__lte=1440), name="preferences_timeout_valid"
            ),
        ]

    def __str__(self):
        return "Preferences"

    def save(self, *args, **kwargs):
        self.id = 1
        # always "update, and insert only if the row is missing": never a second INSERT of id 1
        self._state.adding = False
        kwargs.pop("force_insert", None)
        super().save(*args, **kwargs)
        from .store import forget_cached

        forget_cached()

    def order_rule(self, status: str) -> str:
        """The rule for deleting an order in the given status (an accepted order is never archived)."""
        if status == "completed":
            return self.completed_order_rule
        if status == "canceled":
            return self.canceled_order_rule
        return self.Rule.DISCARD
