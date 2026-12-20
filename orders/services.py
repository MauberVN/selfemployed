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
from datetime import timezone as dt_timezone
from decimal import Decimal
from typing import Iterable, Optional

from django.db import DatabaseError, IntegrityError, connection, transaction

from catalog.models import Service
from clients.models import Client

from .models import ArchivedOrder, ArchivedOrderItem, Order, OrderItem
from django.utils.translation import gettext as _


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


class InvalidDatesError(OrderServiceError):
    """The dates of an order contradict each other (e.g. planned date before the accepted date)."""


class ItemError(OrderServiceError):
    """An item does not belong to the order."""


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
class ItemChange:
    """One line of an edited order.

    item_id is None for a new line. An existing line can get another service: it is then replaced
    by a new line (an inactive service is refused, as for any new line); unit_price=None keeps the
    stored price of an unchanged service and takes the price of the new one otherwise.
    delete=True removes the line.
    """

    service: Optional[Service]  # None only for a removed line whose service field was not valid
    quantity: int
    unit_price: Optional[Decimal] = None
    item_id: Optional[int] = None
    delete: bool = False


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
    planned_at: Optional[datetime] = None,
) -> Order:
    """Create an order with its items. The planned date is calculated by the database unless
    it is given by hand (planned_at)."""
    items = list(items)
    if not items:
        raise EmptyOrderError(_("Заказ должен содержать хотя бы одну услугу."))

    service_ids = [item.service.pk for item in items]
    if len(set(service_ids)) != len(service_ids):
        raise DuplicateServiceError(_("Одна услуга указана в заказе несколько раз."))
    if any(item.quantity <= 0 for item in items):
        raise InvalidQuantityError(_("Количество должно быть больше нуля."))

    active_ids = set(
        Service.objects.filter(pk__in=service_ids, is_active=True).values_list("pk", flat=True)
    )
    inactive = [item.service for item in items if item.service.pk not in active_ids]
    if inactive:
        names = ", ".join(service.name for service in inactive)
        raise InactiveServiceError(_("Услуги недоступны для новых заказов: %(names)s.") % {"names": names})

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
    if planned_at is not None and not _same_minute(planned_at, order.planned_at):
        _update_order_row(order.pk, planned_at=planned_at)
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


def _floor_minute(value: datetime) -> datetime:
    return value.astimezone(dt_timezone.utc).replace(second=0, microsecond=0)


def _same_minute(first: Optional[datetime], second: Optional[datetime]) -> bool:
    """Date fields of the forms have a precision of one minute, stored dates are more precise:
    a value typed back unchanged must not count as an edit."""
    if first is None or second is None:
        return first is second
    return _floor_minute(first) == _floor_minute(second)


def _update_order_row(order_id: int, **fields) -> None:
    """UPDATE of the orders row (database triggers fire); contradicting dates are reported."""
    try:
        with transaction.atomic():
            Order.objects.filter(pk=order_id).update(**fields)
    except IntegrityError as exc:
        raise InvalidDatesError(
            _(
                "Даты заказа противоречат друг другу: плановая, завершения и отмены "
                "не могут быть раньше даты принятия."
            )
        ) from exc


def _locked_order(order_id: int) -> Order:
    try:
        return Order.objects.select_for_update().get(pk=order_id)
    except Order.DoesNotExist:
        raise NotFoundError(_("Заказ не найден: возможно, он уже удалён.")) from None


@transaction.atomic
def update_order(
    order_id: int,
    *,
    client: Client,
    description: str,
    items: Iterable[ItemChange],
    accepted_at: Optional[datetime] = None,
    planned_at: Optional[datetime] = None,
    completed_at: Optional[datetime] = None,
    canceled_at: Optional[datetime] = None,
) -> Order:
    """Edit an order, its lines and its dates in one transaction.

    The order is read again (and locked) here, so a stale object from a form cannot overwrite
    anything. Dates: a value equal (to the minute) to the stored one is not an edit.
      * changing the lines (also the service of a line) recalculates the planned date (trigger);
      * changing the accepted date recalculates it too, unless the planned date is also edited;
      * an edited planned date is applied after the lines, so it survives until the next
        change of the lines;
      * completed_at / canceled_at can be edited only while the order has that status.
    """
    order = _locked_order(order_id)
    changes = list(items)
    kept = [change for change in changes if not change.delete]
    if not kept:
        raise EmptyOrderError(_("Заказ должен содержать хотя бы одну услугу."))
    kept_ids = [change.service.pk for change in kept]
    if len(set(kept_ids)) != len(kept_ids):
        raise DuplicateServiceError(_("Одна услуга указана в заказе несколько раз."))
    if any(change.quantity <= 0 for change in kept):
        raise InvalidQuantityError(_("Количество должно быть больше нуля."))

    existing = {item.pk: item for item in order.items.all()}
    for change in changes:
        if change.item_id is not None and change.item_id not in existing:
            raise ItemError(_("Позиция не относится к этому заказу."))

    def is_moved(change: ItemChange) -> bool:
        """An existing line whose service was changed."""
        return change.item_id is not None and existing[change.item_id].service_id != change.service.pk

    # a line with another service counts as a new line: the service has to be active
    added = [change for change in kept if change.item_id is None or is_moved(change)]
    active_ids = set(
        Service.objects.filter(
            pk__in=[change.service.pk for change in added], is_active=True
        ).values_list("pk", flat=True)
    )
    inactive = [change.service for change in added if change.service.pk not in active_ids]
    if inactive:
        names = ", ".join(service.name for service in inactive)
        raise InactiveServiceError(_("Услуги недоступны для новых позиций: %(names)s.") % {"names": names})

    original_planned = order.planned_at

    # Remove first (also the lines whose service changed), then change, then add: a service can
    # be removed and added again, or two lines can swap their services, in one edit without
    # meeting the "one line per service" constraint.
    for change in changes:
        if change.item_id is not None and (change.delete or is_moved(change)):
            existing[change.item_id].delete()
    for change in kept:
        if change.item_id is None or is_moved(change):
            continue
        item = existing[change.item_id]
        new_price = change.unit_price if change.unit_price is not None else item.unit_price
        if item.quantity != change.quantity or item.unit_price != new_price:
            item.quantity, item.unit_price = change.quantity, new_price
            item.save(update_fields=["quantity", "unit_price"])
    for change in added:
        OrderItem.objects.create(
            order=order,
            service=change.service,
            quantity=change.quantity,
            unit_price=change.unit_price if change.unit_price is not None else change.service.price,
        )

    fields = {"client": client, "description": description}
    if accepted_at is not None and not _same_minute(accepted_at, order.accepted_at):
        fields["accepted_at"] = accepted_at
    if planned_at is not None and not _same_minute(planned_at, original_planned):
        fields["planned_at"] = planned_at
    if (
        order.status == Order.Status.COMPLETED
        and completed_at is not None
        and not _same_minute(completed_at, order.completed_at)
    ):
        fields["completed_at"] = completed_at
    if (
        order.status == Order.Status.CANCELED
        and canceled_at is not None
        and not _same_minute(canceled_at, order.canceled_at)
    ):
        fields["canceled_at"] = canceled_at
    _update_order_row(order.pk, **fields)
    order.refresh_from_db()
    return order


@transaction.atomic
def change_status(order_id: int, status: str) -> Order:
    """Move an order to another status (any transition is allowed). The closing dates are set
    and cleared by the database trigger."""
    if status not in Order.Status.values:
        raise OrderServiceError(_("Неизвестный статус заказа."))
    order = _locked_order(order_id)
    if order.status != status:
        _update_order_row(order.pk, status=status)
        order.refresh_from_db()
    return order


@transaction.atomic
def delete_archived_order(archived_order_id: int) -> None:
    """Archived orders cannot be edited, but they can be deleted (e.g. archived by mistake)."""
    deleted, _details = ArchivedOrder.objects.filter(pk=archived_order_id).delete()
    if not deleted:
        raise NotFoundError(_("Архивная запись не найдена: возможно, она уже удалена."))
