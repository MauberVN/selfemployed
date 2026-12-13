from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Case, F, Q, Value, When
from django.db.models.functions import Now
from django.utils import timezone

from catalog.models import Service
from clients.models import Client

_MONEY = {
    "max_digits": 12,
    "decimal_places": 2,
    "validators": [MinValueValidator(Decimal("0"))],
}


class Order(models.Model):
    class Status(models.TextChoices):
        ACCEPTED = "accepted", "Принят"
        COMPLETED = "completed", "Завершён"
        CANCELED = "canceled", "Отменён"

    # A client cannot be deleted while they still have orders. Deleting a client is done by
    # a dedicated service function (step 2), which decides what happens to their orders.
    client = models.ForeignKey(
        Client, on_delete=models.PROTECT, related_name="orders", verbose_name="клиент"
    )
    description = models.TextField("описание", blank=True, default="")
    status = models.CharField(
        "статус", max_length=9, choices=Status.choices, default=Status.ACCEPTED
    )
    accepted_at = models.DateTimeField("принят", default=timezone.now, db_default=Now())
    # planned_at, completed_at and canceled_at are filled in automatically by database
    # triggers (step 2); they can still be edited by hand.
    planned_at = models.DateTimeField("плановое завершение", blank=True)
    completed_at = models.DateTimeField("завершён", null=True, blank=True)
    canceled_at = models.DateTimeField("отменён", null=True, blank=True)

    class Meta:
        db_table = "orders"
        verbose_name = "заказ"
        verbose_name_plural = "заказы"
        ordering = ["-accepted_at"]
        indexes = [
            # list of current orders by deadline (the index holds only active orders)
            models.Index(
                fields=["planned_at"],
                name="orders_active_planned_idx",
                condition=Q(status="accepted"),
            ),
            # statistics over completed orders for a period
            models.Index(
                fields=["completed_at"],
                name="orders_completed_at_idx",
                condition=Q(status="completed"),
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=["accepted", "completed", "canceled"]),
                name="orders_status_valid",
            ),
            # completed_at is filled exactly when the status is "completed" ...
            models.CheckConstraint(
                condition=(
                    (Q(status="completed") & Q(completed_at__isnull=False))
                    | (~Q(status="completed") & Q(completed_at__isnull=True))
                ),
                name="orders_completed_at_matches_status",
            ),
            # ... and canceled_at exactly when the status is "canceled".
            models.CheckConstraint(
                condition=(
                    (Q(status="canceled") & Q(canceled_at__isnull=False))
                    | (~Q(status="canceled") & Q(canceled_at__isnull=True))
                ),
                name="orders_canceled_at_matches_status",
            ),
            models.CheckConstraint(
                condition=Q(planned_at__gte=F("accepted_at")),
                name="orders_planned_not_before_accepted",
            ),
            models.CheckConstraint(
                condition=Q(completed_at__isnull=True) | Q(completed_at__gte=F("accepted_at")),
                name="orders_completed_not_before_accepted",
            ),
            models.CheckConstraint(
                condition=Q(canceled_at__isnull=True) | Q(canceled_at__gte=F("accepted_at")),
                name="orders_canceled_not_before_accepted",
            ),
        ]

    def __str__(self) -> str:
        return f"Заказ №{self.pk}"


class OrderItem(models.Model):
    order = models.ForeignKey(
        Order, on_delete=models.CASCADE, related_name="items", verbose_name="заказ"
    )
    # A service that is used in an order cannot be deleted; make it inactive instead.
    service = models.ForeignKey(
        Service, on_delete=models.PROTECT, related_name="order_items", verbose_name="услуга"
    )
    quantity = models.IntegerField("количество", validators=[MinValueValidator(1)])
    # Price per unit at the moment the service was added to the order: later changes of the
    # service price do not affect existing orders. Can be edited by hand.
    unit_price = models.DecimalField("цена за единицу", **_MONEY)

    class Meta:
        db_table = "order_items"
        verbose_name = "позиция заказа"
        verbose_name_plural = "позиции заказа"
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="order_items_quantity_positive"),
            models.CheckConstraint(
                condition=Q(unit_price__gte=0), name="order_items_unit_price_non_negative"
            ),
            models.UniqueConstraint(
                fields=["order", "service"], name="order_items_unique_service_per_order"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.service} × {self.quantity}"


class ArchivedOrder(models.Model):
    """A closed order kept only for statistics. Holds no personal data."""

    accepted_at = models.DateTimeField("принят")
    planned_at = models.DateTimeField("плановое завершение")
    completed_at = models.DateTimeField("завершён", null=True, blank=True)
    canceled_at = models.DateTimeField("отменён", null=True, blank=True)
    # The status is derived from the dates by the database (generated column), so it can never
    # disagree with them.
    status = models.GeneratedField(
        expression=Case(
            When(completed_at__isnull=False, then=Value("completed")),
            default=Value("canceled"),
        ),
        output_field=models.CharField(max_length=9),
        db_persist=True,
        verbose_name="статус",
    )

    class Meta:
        db_table = "archived_orders"
        verbose_name = "архивный заказ"
        verbose_name_plural = "архивные заказы"
        ordering = ["-accepted_at"]
        indexes = [
            models.Index(
                fields=["completed_at"],
                name="archived_completed_at_idx",
                condition=Q(completed_at__isnull=False),
            ),
            models.Index(
                fields=["canceled_at"],
                name="archived_canceled_at_idx",
                condition=Q(canceled_at__isnull=False),
            ),
        ]
        constraints = [
            # exactly one of the two closing dates is filled
            models.CheckConstraint(
                condition=(
                    (Q(completed_at__isnull=False) & Q(canceled_at__isnull=True))
                    | (Q(completed_at__isnull=True) & Q(canceled_at__isnull=False))
                ),
                name="archived_orders_exactly_one_closing_date",
            ),
            models.CheckConstraint(
                condition=Q(planned_at__gte=F("accepted_at")),
                name="archived_orders_planned_not_before_accepted",
            ),
            models.CheckConstraint(
                condition=Q(completed_at__isnull=True) | Q(completed_at__gte=F("accepted_at")),
                name="archived_orders_completed_not_before_accepted",
            ),
            models.CheckConstraint(
                condition=Q(canceled_at__isnull=True) | Q(canceled_at__gte=F("accepted_at")),
                name="archived_orders_canceled_not_before_accepted",
            ),
        ]

    def __str__(self) -> str:
        return f"Архивный заказ №{self.pk}"


class ArchivedOrderItem(models.Model):
    archived_order = models.ForeignKey(
        ArchivedOrder,
        on_delete=models.CASCADE,
        related_name="items",
        verbose_name="архивный заказ",
    )
    # A copy of the service name: the service itself may be deleted later.
    service_name = models.CharField("название услуги", max_length=150)
    quantity = models.IntegerField("количество", validators=[MinValueValidator(1)])
    unit_price = models.DecimalField("цена за единицу", **_MONEY)

    class Meta:
        db_table = "archived_order_items"
        verbose_name = "позиция архивного заказа"
        verbose_name_plural = "позиции архивных заказов"
        indexes = [
            # top services in statistics
            models.Index(fields=["service_name"], name="archived_items_name_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0), name="archived_order_items_quantity_positive"
            ),
            models.CheckConstraint(
                condition=Q(unit_price__gte=0),
                name="archived_order_items_unit_price_non_negative",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.service_name} × {self.quantity}"
