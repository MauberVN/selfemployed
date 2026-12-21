from datetime import timedelta
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _


class Service(models.Model):
    name = models.CharField(_("название"), max_length=150, unique=True)
    price = models.DecimalField(
        _("цена"),
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0"))],
    )
    # Required and strictly positive: the planned date of an order is calculated from it
    # (CHECK services_duration_positive). There is deliberately no default value.
    estimated_duration = models.DurationField(
        _("оценочная продолжительность"),
        help_text=_("Календарное время на одну штуку услуги."),
    )
    is_active = models.BooleanField(
        _("активна"),
        default=True,
        help_text=_("Неактивную услугу нельзя добавить в новые заказы."),
    )

    class Meta:
        db_table = "services"
        verbose_name = _("услуга")
        verbose_name_plural = _("услуги")
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(condition=Q(price__gte=0), name="services_price_non_negative"),
            models.CheckConstraint(
                condition=Q(estimated_duration__gt=timedelta(0)),
                name="services_duration_positive",
            ),
        ]

    def __str__(self) -> str:
        return self.name
