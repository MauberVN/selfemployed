"""Business-logic layer for orders.

Views call these functions instead of touching the models directly. Every function runs in a
single database transaction: either everything is done or nothing is.

Deleting and archiving are separate ideas:
  * "delete" removes data for good;
  * "archive" copies a CLOSED order (completed / canceled) into the archive tables first, without
    any personal data (no client, no description, the service name is copied), and then removes it.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Iterable, Optional

from django.db import transaction

from catalog.models import Service
from clients.models import Client

from .models import ArchivedOrder, ArchivedOrderItem, Order, OrderItem


class OrderServiceError(Exception):
    """Base class for errors raised by the order services."""


class EmptyOrderError(OrderServiceError):
    """An order must contain at least one item."""


class InvalidQuantityError(OrderServiceError):
    """Quantity of an item must be a positive number."""


class DuplicateServiceError(OrderServiceError):
    """The same service was given twice for one order."""


class InactiveServiceError(OrderServiceError):
    """An inactive (or missing) service cannot be added to a new order."""


class ArchiveNotAllowedError(OrderServiceError):
    """Only completed and canceled orders can be archived."""


@dataclass(frozen=True)
class OrderItemData:
    """One line of a new order. If unit_price is None the current service price is used."""

    service: Service
    quantity: int
    unit_price: Optional[Decimal] = None


@dataclass(frozen=True)
class ClientDeletionResult:
    archived_orders: int
    deleted_orders: int


@transaction.atomic
def create_order(
    client: Client,
    items: Iterable[OrderItemData],
    *,
    description: str = "",
    accepted_at: Optional[datetime] = None,
) -> Order:
    """Create an order with its items. The planned date is calculated by the database."""
    items = list(items)
    if not items:
        raise EmptyOrderError("Заказ должен содержать хотя бы одну услугу.")

    service_ids = [item.service.pk for item in items]
    if len(set(service_ids)) != len(service_ids):
        raise DuplicateServiceError("Одна услуга указана в заказе несколько раз.")
    if any(item.quantity <= 0 for item in items):
        raise InvalidQuantityError("Количество должно быть больше нуля.")

    active_ids = set(
        Service.objects.filter(pk__in=service_ids, is_active=True).values_list("pk", flat=True)
    )
    inactive = [item.service for item in items if item.service.pk not in active_ids]
    if inactive:
        names = ", ".join(service.name for service in inactive)
        raise InactiveServiceError(f"Услуги недоступны для новых заказов: {names}.")

    extra = {"accepted_at": accepted_at} if accepted_at is not None else {}
    order = Order.objects.create(client=client, description=description, **extra)
    OrderItem.objects.bulk_create(
        [
            OrderItem(
                order=order,
                service=item.service,
                quantity=item.quantity,
                unit_price=item.unit_price if item.unit_price is not None else item.service.price,
            )
            for item in items
        ]
    )
    # planned_at was filled in by triggers: read the order again.
    order.refresh_from_db()
    return order


@transaction.atomic
def delete_order(order: Order, archive: bool) -> Optional[ArchivedOrder]:
    """Delete an order. With archive=True it is first copied to the archive (statistics only).

    Only completed and canceled orders can be archived; an accepted order can only be deleted.
    Returns the archived order or None.
    """
    order = Order.objects.select_for_update().get(pk=order.pk)  # fresh data, locked

    archived = None
    if archive:
        if order.status == Order.Status.ACCEPTED:
            raise ArchiveNotAllowedError(
                "Заказ в статусе «Принят» нельзя сохранить в статистике: "
                "сначала завершите или отмените его."
            )
        archived = ArchivedOrder.objects.create(
            accepted_at=order.accepted_at,
            planned_at=order.planned_at,
            completed_at=order.completed_at,
            canceled_at=order.canceled_at,
        )
        ArchivedOrderItem.objects.bulk_create(
            [
                ArchivedOrderItem(
                    archived_order=archived,
                    service_name=item.service.name,
                    quantity=item.quantity,
                    unit_price=item.unit_price,
                )
                for item in order.items.select_related("service")
            ]
        )
        archived.refresh_from_db()  # status is a generated column

    order.delete()  # items are deleted together with the order
    return archived


@transaction.atomic
def delete_client(client: Client, archive_orders: bool) -> ClientDeletionResult:
    """Delete a client together with all their orders.

    archive_orders=True  - the orders go to the archive (statistics) first; not possible while
                           the client has an order in the status "accepted".
    archive_orders=False - the orders are deleted for good.
    """
    client = Client.objects.select_for_update().get(pk=client.pk)
    orders = list(client.orders.select_for_update())

    if archive_orders:
        open_orders = [order for order in orders if order.status == Order.Status.ACCEPTED]
        if open_orders:
            raise ArchiveNotAllowedError(
                f"У клиента есть незавершённые заказы ({len(open_orders)}): "
                "завершите или отмените их либо удалите без сохранения в статистике."
            )

    archived = 0
    for order in orders:
        if delete_order(order, archive=archive_orders) is not None:
            archived += 1

    client.delete()
    return ClientDeletionResult(archived_orders=archived, deleted_orders=len(orders) - archived)
