"""Business-logic layer for orders.

Views call these functions instead of touching the models directly. Every function runs in a
single database transaction: either everything is done or nothing is.

Deleting and archiving are separate ideas:
  * "delete" removes data for good;
  * "archive" copies a CLOSED order (completed / canceled) into the archive tables first, without
    any personal data (no client, no description, the service name is copied), and then removes it.

Deleting and archiving are done by PostgreSQL stored procedures (sp_delete_order and
sp_delete_client, migration 0004); the functions below call them and turn database errors into
Python exceptions.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Iterable, Optional

from django.db import DatabaseError, connection, transaction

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


class NotFoundError(OrderServiceError):
    """The order or the client does not exist."""


# SQLSTATE codes raised by the stored procedures (see migration 0004)
_SQLSTATE_NOT_FOUND = "SE001"
_SQLSTATE_ARCHIVE_NOT_ALLOWED = "SE002"


def _call(sql: str, params: list):
    """Call a stored procedure and return its OUT parameters as a tuple."""
    with connection.cursor() as cursor:
        try:
            cursor.execute(sql, params)
            return cursor.fetchone()
        except DatabaseError as exc:
            cause = exc.__cause__
            sqlstate = getattr(cause, "sqlstate", None)
            message = getattr(getattr(cause, "diag", None), "message_primary", None) or str(exc)
            if sqlstate == _SQLSTATE_NOT_FOUND:
                raise NotFoundError(message) from exc
            if sqlstate == _SQLSTATE_ARCHIVE_NOT_ALLOWED:
                raise ArchiveNotAllowedError(message) from exc
            raise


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
    (archived_id,) = _call("CALL sp_delete_order(%s::bigint, %s::boolean, NULL)", [order.pk, archive])
    return ArchivedOrder.objects.get(pk=archived_id) if archived_id is not None else None


@transaction.atomic
def delete_client(client: Client, archive_orders: bool) -> ClientDeletionResult:
    """Delete a client together with all their orders.

    archive_orders=True  - the orders go to the archive (statistics) first; not possible while
                           the client has an order in the status "accepted".
    archive_orders=False - the orders are deleted for good.
    """
    archived, deleted = _call(
        "CALL sp_delete_client(%s::bigint, %s::boolean, NULL, NULL)", [client.pk, archive_orders]
    )
    return ClientDeletionResult(archived_orders=archived, deleted_orders=deleted)
