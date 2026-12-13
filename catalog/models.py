from datetime import timedelta
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q


class Service(models.Model):
    name = models.CharField("название", max_length=150, unique=True)
    price = models.DecimalField(
        "цена",
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0"))],
    )
    estimated_duration = models.DurationField(
        "оценочная длительность",
        default=timedelta(0),
        help_text="Календарное время на одну штуку услуги.",
    )
    is_active = models.BooleanField(
        "активна",
        default=True,
        help_text="Неактивную услугу нельзя добавить в новые заказы.",
    )

    class Meta:
        db_table = "services"
        verbose_name = "услуга"
        verbose_name_plural = "услуги"
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(condition=Q(price__gte=0), name="services_price_non_negative"),
            models.CheckConstraint(
                condition=Q(estimated_duration__gte=timedelta(0)),
                name="services_duration_non_negative",
            ),
        ]

    def __str__(self) -> str:
        return self.name
