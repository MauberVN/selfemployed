"""Tests of the business-logic layer (orders/services.py)."""

from datetime import timedelta
from decimal import Decimal
from django.db import DatabaseError, connection
from django.test import TestCase

from catalog.models import Service
from clients.models import Client

from . import services
from .models import ArchivedOrder, ArchivedOrderItem, Order, OrderItem
from .services import OrderItemData


def break_deleting_from(table):
    """Make every DELETE on `table` fail (rolled back together with the test transaction)."""
    with connection.cursor() as cursor:
        cursor.execute(
            "CREATE FUNCTION fail_delete() RETURNS trigger AS $$ "
            "BEGIN RAISE EXCEPTION 'simulated failure'; END; $$ LANGUAGE plpgsql"
        )
        cursor.execute(
            f"CREATE TRIGGER trg_fail_delete BEFORE DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION fail_delete()"
        )


class ServicesTestBase(TestCase):
    def setUp(self):
        self.client_obj = Client.objects.create(phone="+375291234567", name="Иван")
        self.site = Service.objects.create(
            name="Сайт", price=Decimal("100.00"), estimated_duration=timedelta(hours=2)
        )
        self.fix = Service.objects.create(
            name="Правка", price=Decimal("10.00"), estimated_duration=timedelta(minutes=30)
        )

    def new_order(self, client=None, status=None):
        order = services.create_order(
            client or self.client_obj,
            [OrderItemData(self.site, 2), OrderItemData(self.fix, 1, Decimal("8.00"))],
            description="Секретное описание",
        )
        if status:
            order.status = status
            order.save()
            order.refresh_from_db()
        return order


class CreateOrderTests(ServicesTestBase):
    def test_creates_order_with_items_and_planned_date(self):
        order = self.new_order()
        self.assertEqual(order.status, Order.Status.ACCEPTED)
        self.assertEqual(order.items.count(), 2)
        self.assertEqual(order.planned_at, order.accepted_at + timedelta(hours=4, minutes=30))

    def test_unit_price_defaults_to_the_service_price_and_can_be_overridden(self):
        order = self.new_order()
        prices = {item.service.name: item.unit_price for item in order.items.select_related("service")}
        self.assertEqual(prices, {"Сайт": Decimal("100.00"), "Правка": Decimal("8.00")})

    def test_price_change_after_creation_does_not_change_the_order(self):
        order = self.new_order()
        self.site.price = Decimal("999.00")
        self.site.save()
        self.assertEqual(order.items.get(service=self.site).unit_price, Decimal("100.00"))

    def test_order_needs_at_least_one_item(self):
        with self.assertRaises(services.EmptyOrderError):
            services.create_order(self.client_obj, [])
        self.assertFalse(Order.objects.exists())

    def test_quantity_must_be_positive(self):
        for quantity in (0, -3):
            with self.subTest(quantity=quantity), self.assertRaises(services.InvalidQuantityError):
                services.create_order(self.client_obj, [OrderItemData(self.site, quantity)])
        self.assertFalse(Order.objects.exists())

    def test_same_service_twice_is_rejected(self):
        with self.assertRaises(services.DuplicateServiceError):
            services.create_order(
                self.client_obj, [OrderItemData(self.site, 1), OrderItemData(self.site, 2)]
            )

    def test_inactive_service_is_rejected_and_nothing_is_created(self):
        self.fix.is_active = False
        self.fix.save()
        with self.assertRaises(services.InactiveServiceError):
            services.create_order(
                self.client_obj, [OrderItemData(self.site, 1), OrderItemData(self.fix, 1)]
            )
        self.assertFalse(Order.objects.exists())
        self.assertFalse(OrderItem.objects.exists())

    def test_service_deactivated_after_the_object_was_loaded_is_rejected(self):
        stale = Service.objects.get(pk=self.site.pk)  # still looks active in memory
        Service.objects.filter(pk=self.site.pk).update(is_active=False)
        with self.assertRaises(services.InactiveServiceError):
            services.create_order(self.client_obj, [OrderItemData(stale, 1)])

    def test_inactive_service_stays_in_an_existing_order(self):
        order = self.new_order()
        self.site.is_active = False
        self.site.save()
        self.assertEqual(order.items.count(), 2)


class DeleteOrderTests(ServicesTestBase):
    def test_delete_without_archive_removes_the_order_for_good(self):
        order = self.new_order(status=Order.Status.COMPLETED)
        result = services.delete_order(order, archive=False)
        self.assertIsNone(result)
        self.assertFalse(Order.objects.exists())
        self.assertFalse(OrderItem.objects.exists())
        self.assertFalse(ArchivedOrder.objects.exists())

    def test_accepted_order_can_be_deleted_without_archive(self):
        order = self.new_order()
        services.delete_order(order, archive=False)
        self.assertFalse(Order.objects.exists())

    def test_accepted_order_cannot_be_archived_and_stays_untouched(self):
        order = self.new_order()
        with self.assertRaises(services.ArchiveNotAllowedError):
            services.delete_order(order, archive=True)
        self.assertTrue(Order.objects.filter(pk=order.pk).exists())
        self.assertEqual(order.items.count(), 2)
        self.assertFalse(ArchivedOrder.objects.exists())

    def test_completed_order_is_archived_with_items_and_without_personal_data(self):
        order = self.new_order(status=Order.Status.COMPLETED)
        archived = services.delete_order(order, archive=True)

        self.assertFalse(Order.objects.exists())
        self.assertEqual(archived.status, "completed")
        self.assertEqual(archived.accepted_at, order.accepted_at)
        self.assertEqual(archived.planned_at, order.planned_at)
        self.assertEqual(archived.completed_at, order.completed_at)
        self.assertIsNone(archived.canceled_at)

        items = {(i.service_name, i.quantity, i.unit_price) for i in archived.items.all()}
        self.assertEqual(
            items, {("Сайт", 2, Decimal("100.00")), ("Правка", 1, Decimal("8.00"))}
        )
        self.assertNotIn("Иван", repr(list(connection_dump())))
        self.assertNotIn("Секретное описание", repr(list(connection_dump())))
        self.assertNotIn("+375291234567", repr(list(connection_dump())))

    def test_canceled_order_is_archived_as_canceled(self):
        order = self.new_order(status=Order.Status.CANCELED)
        archived = services.delete_order(order, archive=True)
        self.assertEqual(archived.status, "canceled")
        self.assertIsNone(archived.completed_at)
        self.assertIsNotNone(archived.canceled_at)

    def test_archived_service_name_survives_deleting_the_service(self):
        order = self.new_order(status=Order.Status.COMPLETED)
        services.delete_order(order, archive=True)
        self.site.delete()
        self.assertTrue(ArchivedOrderItem.objects.filter(service_name="Сайт").exists())

    def test_stale_order_object_is_reloaded_before_archiving(self):
        order = self.new_order()
        stale = Order.objects.get(pk=order.pk)  # status "accepted" in memory
        Order.objects.filter(pk=order.pk).update(status="canceled", canceled_at=order.accepted_at)
        archived = services.delete_order(stale, archive=True)
        self.assertEqual(archived.status, "canceled")

    def test_failure_while_archiving_rolls_everything_back(self):
        order = self.new_order(status=Order.Status.COMPLETED)
        break_deleting_from("orders")  # the last step of the procedure fails
        with self.assertRaises(DatabaseError):
            services.delete_order(order, archive=True)
        self.assertTrue(Order.objects.filter(pk=order.pk).exists())
        self.assertEqual(order.items.count(), 2)
        self.assertFalse(ArchivedOrder.objects.exists())
        self.assertFalse(ArchivedOrderItem.objects.exists())

    def test_unknown_order_raises_not_found(self):
        order = self.new_order()
        order.delete()
        with self.assertRaises(services.NotFoundError):
            services.delete_order(order, archive=False)

    def test_procedure_can_be_called_directly_from_sql(self):
        order = self.new_order(status=Order.Status.COMPLETED)
        with connection.cursor() as cursor:
            cursor.execute("CALL sp_delete_order(%s::bigint, true, NULL)", [order.pk])
            (archived_id,) = cursor.fetchone()
        self.assertEqual(ArchivedOrder.objects.get(pk=archived_id).status, "completed")
        self.assertFalse(Order.objects.exists())


def connection_dump():
    """All values of the archive tables as plain tuples (to check that no personal data leaked)."""
    with connection.cursor() as cursor:
        for table in ("archived_orders", "archived_order_items"):
            cursor.execute(f"SELECT * FROM {table}")
            yield from cursor.fetchall()


class DeleteClientTests(ServicesTestBase):
    def test_client_without_orders_is_simply_deleted(self):
        result = services.delete_client(self.client_obj, archive_orders=True)
        self.assertEqual((result.archived_orders, result.deleted_orders), (0, 0))
        self.assertFalse(Client.objects.exists())

    def test_closed_orders_are_archived_and_the_client_is_deleted(self):
        self.new_order(status=Order.Status.COMPLETED)
        self.new_order(status=Order.Status.CANCELED)
        result = services.delete_client(self.client_obj, archive_orders=True)

        self.assertEqual((result.archived_orders, result.deleted_orders), (2, 0))
        self.assertFalse(Client.objects.exists())
        self.assertFalse(Order.objects.exists())
        self.assertEqual(
            sorted(ArchivedOrder.objects.values_list("status", flat=True)), ["canceled", "completed"]
        )
        self.assertEqual(ArchivedOrderItem.objects.count(), 4)

    def test_archiving_is_blocked_while_the_client_has_an_accepted_order(self):
        self.new_order(status=Order.Status.COMPLETED)
        self.new_order()  # accepted
        result = services.delete_client(self.client_obj, archive_orders=True)
        # the closed order is kept in the statistics, the accepted one is only deleted
        self.assertEqual((result.archived_orders, result.deleted_orders), (1, 1))
        self.assertFalse(Client.objects.exists())
        self.assertEqual(list(ArchivedOrder.objects.values_list("status", flat=True)), ["completed"])

    def test_delete_without_archive_removes_the_client_and_all_orders(self):
        self.new_order(status=Order.Status.COMPLETED)
        self.new_order()  # accepted
        result = services.delete_client(self.client_obj, archive_orders=False)
        self.assertEqual((result.archived_orders, result.deleted_orders), (0, 2))
        self.assertFalse(Client.objects.exists())
        self.assertFalse(Order.objects.exists())
        self.assertFalse(ArchivedOrder.objects.exists())

    def test_other_clients_are_not_affected(self):
        other = Client.objects.create(phone="+375441112233")
        self.new_order(client=other, status=Order.Status.COMPLETED)
        self.new_order(status=Order.Status.COMPLETED)
        services.delete_client(self.client_obj, archive_orders=True)
        self.assertTrue(Client.objects.filter(pk=other.pk).exists())
        self.assertEqual(Order.objects.filter(client=other).count(), 1)
        self.assertEqual(ArchivedOrder.objects.count(), 1)

    def test_failure_at_the_last_step_rolls_everything_back(self):
        self.new_order(status=Order.Status.COMPLETED)
        self.new_order(status=Order.Status.CANCELED)
        break_deleting_from("clients")  # orders are archived first, then deleting the client fails
        with self.assertRaises(DatabaseError):
            services.delete_client(self.client_obj, archive_orders=True)
        self.assertTrue(Client.objects.exists())
        self.assertEqual(Order.objects.count(), 2)
        self.assertFalse(ArchivedOrder.objects.exists())
        self.assertFalse(ArchivedOrderItem.objects.exists())

    def test_unknown_client_raises_not_found(self):
        self.client_obj.delete()
        with self.assertRaises(services.NotFoundError):
            services.delete_client(self.client_obj, archive_orders=True)

    def test_procedure_returns_counts_when_called_from_sql(self):
        self.new_order(status=Order.Status.COMPLETED)
        self.new_order()  # accepted: cannot be archived, so it is deleted
        with connection.cursor() as cursor:
            cursor.execute(
                "CALL sp_delete_client(%s::bigint, false, NULL, NULL)", [self.client_obj.pk]
            )
            archived, deleted = cursor.fetchone()
        self.assertEqual((archived, deleted), (0, 2))

    def test_protect_still_guards_direct_deletion(self):
        from django.db.models import ProtectedError

        self.new_order()
        with self.assertRaises(ProtectedError):
            self.client_obj.delete()
