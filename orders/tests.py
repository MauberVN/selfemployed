from datetime import timedelta
from decimal import Decimal

from django.db import DataError, IntegrityError, connection, transaction
from django.db.models import ProtectedError
from django.test import TestCase
from django.utils import timezone

from catalog.models import Service
from clients.models import Client

from .models import ArchivedOrder, ArchivedOrderItem, Order, OrderItem
from .testing import allow_orders_without_services


class OrderTestBase(TestCase):
    def setUp(self):
        allow_orders_without_services()
        self.client_obj = Client.objects.create(phone="+375291234567", name="Иван")
        self.service = Service.objects.create(name="Логотип", price=Decimal("150.00"), estimated_duration=timedelta(hours=1))
        self.t0 = timezone.now()

    def make_order(self, **kwargs):
        defaults = {
            "client": self.client_obj,
            "accepted_at": self.t0,
            "planned_at": self.t0 + timedelta(days=3),
        }
        defaults.update(kwargs)
        return Order.objects.create(**defaults)

    def assert_rejected(self, **kwargs):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_order(**kwargs)

    def disable_order_trigger(self):
        """Switch the orders trigger off (rolled back with the test transaction).

        The CHECK constraints are the last line of defence behind the trigger; to test them on
        their own the trigger must not repair the data first.
        """
        with connection.cursor() as cursor:
            cursor.execute("ALTER TABLE orders DISABLE TRIGGER trg_orders_before_write")


class OrderConstraintTests(OrderTestBase):
    def setUp(self):
        super().setUp()
        self.disable_order_trigger()

    def test_valid_orders_for_every_status(self):
        self.make_order()
        self.make_order(status="completed", completed_at=self.t0 + timedelta(days=1))
        self.make_order(status="canceled", canceled_at=self.t0 + timedelta(hours=1))
        self.assertEqual(Order.objects.count(), 3)

    def test_defaults(self):
        order = self.make_order()
        self.assertEqual(order.status, Order.Status.ACCEPTED)
        self.assertEqual(order.description, "")

    def test_database_default_for_accepted_at(self):
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO orders (client_id, description, status, planned_at) "
                    "VALUES (%s, '', 'accepted', now() + interval '1 day') RETURNING accepted_at",
                    [self.client_obj.pk],
                )
                (accepted_at,) = cursor.fetchone()
        self.assertIsNotNone(accepted_at)

    def test_unknown_status_is_rejected(self):
        # the status is a PostgreSQL ENUM: the database refuses any other value
        with self.assertRaises(DataError), transaction.atomic():
            self.make_order(status="unknown")

    def test_the_status_column_has_the_enum_type(self):
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT table_name, udt_name FROM information_schema.columns "
                "WHERE column_name = 'status' AND table_name IN ('orders', 'archived_orders') ORDER BY 1"
            )
            self.assertEqual(cursor.fetchall(), [("archived_orders", "order_status"), ("orders", "order_status")])
            cursor.execute("SELECT enum_range(NULL::order_status)::text")
            self.assertEqual(cursor.fetchone()[0], "{accepted,completed,canceled}")

    def test_completed_needs_completed_at(self):
        self.assert_rejected(status="completed")

    def test_accepted_must_not_have_closing_dates(self):
        self.assert_rejected(completed_at=self.t0 + timedelta(days=1))
        self.assert_rejected(canceled_at=self.t0 + timedelta(days=1))

    def test_canceled_needs_canceled_at(self):
        self.assert_rejected(status="canceled")

    def test_completed_must_not_have_canceled_at(self):
        self.assert_rejected(
            status="completed",
            completed_at=self.t0 + timedelta(days=1),
            canceled_at=self.t0 + timedelta(days=1),
        )

    def test_planned_not_before_accepted(self):
        self.assert_rejected(planned_at=self.t0 - timedelta(seconds=1))

    def test_completed_not_before_accepted(self):
        self.assert_rejected(status="completed", completed_at=self.t0 - timedelta(seconds=1))

    def test_canceled_not_before_accepted(self):
        self.assert_rejected(status="canceled", canceled_at=self.t0 - timedelta(seconds=1))

    def test_planned_equal_to_accepted_is_allowed(self):
        self.make_order(planned_at=self.t0)


class OrderRelationTests(OrderTestBase):
    def test_client_with_orders_cannot_be_deleted(self):
        self.make_order()
        with self.assertRaises(ProtectedError):
            self.client_obj.delete()

    def test_client_without_orders_can_be_deleted(self):
        self.client_obj.delete()
        self.assertFalse(Client.objects.exists())

    def test_deleting_order_deletes_its_items(self):
        order = self.make_order()
        OrderItem.objects.create(order=order, service=self.service, quantity=2, unit_price=Decimal("150"))
        order.delete()
        self.assertFalse(OrderItem.objects.exists())

    def test_service_used_in_an_order_cannot_be_deleted(self):
        order = self.make_order()
        OrderItem.objects.create(order=order, service=self.service, quantity=1, unit_price=Decimal("150"))
        with self.assertRaises(ProtectedError):
            self.service.delete()

    def test_items_are_available_through_related_name(self):
        order = self.make_order()
        OrderItem.objects.create(order=order, service=self.service, quantity=1, unit_price=Decimal("150"))
        self.assertEqual(order.items.count(), 1)
        self.assertEqual(self.client_obj.orders.count(), 1)


class OrderItemConstraintTests(OrderTestBase):
    def assert_item_rejected(self, order, **kwargs):
        data = {"order": order, "service": self.service, "quantity": 1, "unit_price": Decimal("10")}
        data.update(kwargs)
        with self.assertRaises(IntegrityError), transaction.atomic():
            OrderItem.objects.create(**data)

    def test_quantity_must_be_positive(self):
        order = self.make_order()
        self.assert_item_rejected(order, quantity=0)
        self.assert_item_rejected(order, quantity=-1)

    def test_unit_price_cannot_be_negative(self):
        self.assert_item_rejected(self.make_order(), unit_price=Decimal("-1"))

    def test_zero_unit_price_is_allowed(self):
        OrderItem.objects.create(
            order=self.make_order(), service=self.service, quantity=1, unit_price=Decimal("0")
        )

    def test_same_service_cannot_be_added_twice_to_one_order(self):
        order = self.make_order()
        OrderItem.objects.create(order=order, service=self.service, quantity=1, unit_price=Decimal("10"))
        self.assert_item_rejected(order)

    def test_same_service_can_be_in_different_orders(self):
        for _ in range(2):
            OrderItem.objects.create(
                order=self.make_order(), service=self.service, quantity=1, unit_price=Decimal("10")
            )

    def test_unit_price_is_a_snapshot_independent_of_the_service_price(self):
        order = self.make_order()
        item = OrderItem.objects.create(
            order=order, service=self.service, quantity=1, unit_price=self.service.price
        )
        self.service.price = Decimal("999.00")
        self.service.save()
        item.refresh_from_db()
        self.assertEqual(item.unit_price, Decimal("150.00"))


class ArchivedOrderTests(TestCase):
    def setUp(self):
        allow_orders_without_services()
        self.t0 = timezone.now()

    def make_archived(self, **kwargs):
        data = {"accepted_at": self.t0, "planned_at": self.t0 + timedelta(days=2)}
        data.update(kwargs)
        return ArchivedOrder.objects.create(**data)

    def assert_rejected(self, **kwargs):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_archived(**kwargs)

    def test_status_is_generated_from_the_dates(self):
        done = self.make_archived(completed_at=self.t0 + timedelta(days=1))
        canceled = self.make_archived(canceled_at=self.t0 + timedelta(days=1))
        done.refresh_from_db()
        canceled.refresh_from_db()
        self.assertEqual(done.status, "completed")
        self.assertEqual(canceled.status, "canceled")

    def test_status_follows_a_change_of_the_dates(self):
        order = self.make_archived(completed_at=self.t0 + timedelta(days=1))
        ArchivedOrder.objects.filter(pk=order.pk).update(
            completed_at=None, canceled_at=self.t0 + timedelta(days=1)
        )
        order.refresh_from_db()
        self.assertEqual(order.status, "canceled")

    def test_exactly_one_closing_date_is_required(self):
        self.assert_rejected()
        self.assert_rejected(
            completed_at=self.t0 + timedelta(days=1), canceled_at=self.t0 + timedelta(days=1)
        )

    def test_dates_cannot_precede_the_accepted_date(self):
        self.assert_rejected(planned_at=self.t0 - timedelta(seconds=1), completed_at=self.t0)
        self.assert_rejected(completed_at=self.t0 - timedelta(seconds=1))
        self.assert_rejected(canceled_at=self.t0 - timedelta(seconds=1))

    def test_items_are_deleted_with_the_archived_order(self):
        order = self.make_archived(completed_at=self.t0 + timedelta(days=1))
        ArchivedOrderItem.objects.create(
            archived_order=order, service_name="Логотип", quantity=2, unit_price=Decimal("150")
        )
        order.delete()
        self.assertFalse(ArchivedOrderItem.objects.exists())

    def test_item_constraints(self):
        order = self.make_archived(completed_at=self.t0 + timedelta(days=1))
        for quantity, price in [(0, "1"), (-1, "1"), (1, "-1")]:
            with self.subTest(quantity=quantity, price=price):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    ArchivedOrderItem.objects.create(
                        archived_order=order,
                        service_name="Логотип",
                        quantity=quantity,
                        unit_price=Decimal(price),
                    )

    def test_archived_order_has_no_link_to_a_client(self):
        field_names = {f.name for f in ArchivedOrder._meta.get_fields()}
        self.assertNotIn("client", field_names)
        self.assertNotIn("description", field_names)


class OrderNumberTests(TestCase):
    """The number of a new order is the smallest free one (migration 0008)."""

    def setUp(self):
        allow_orders_without_services()
        self.client_row = Client.objects.create(phone="+375291234567")

    def test_a_freed_number_is_taken_again(self):
        first, second, third = [Order.objects.create(client=self.client_row).pk for _ in range(3)]
        self.assertEqual((first, second, third), (1, 2, 3))
        Order.objects.filter(pk=second).delete()
        self.assertEqual(Order.objects.create(client=self.client_row).pk, 2)
        self.assertEqual(Order.objects.create(client=self.client_row).pk, 4)

    def test_several_rows_of_one_insert_get_different_numbers(self):
        made = Order.objects.bulk_create([Order(client=self.client_row) for _ in range(3)])
        self.assertEqual([order.pk for order in made], [1, 2, 3])
