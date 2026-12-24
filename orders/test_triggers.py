"""Tests of the database triggers (dates of orders)."""

from datetime import timedelta
from decimal import Decimal

from django.db import connection
from django.test import TestCase
from django.utils import timezone

from catalog.models import Service
from clients.models import Client

from .models import Order, OrderItem
from .testing import allow_orders_without_services


class TriggerTestBase(TestCase):
    def setUp(self):
        allow_orders_without_services()
        self.client_obj = Client.objects.create(phone="+375291234567", name="Иван")
        # 2 hours per piece and 30 minutes per piece
        self.long = Service.objects.create(
            name="Сайт", price=Decimal("100"), estimated_duration=timedelta(hours=2)
        )
        self.short = Service.objects.create(
            name="Правка", price=Decimal("10"), estimated_duration=timedelta(minutes=30)
        )
        self.t0 = timezone.now() - timedelta(days=1)

    def make_order(self, **kwargs):
        data = {"client": self.client_obj, "accepted_at": self.t0}
        data.update(kwargs)
        return Order.objects.create(**data)

    def add_item(self, order, service, quantity=1, price="1"):
        return OrderItem.objects.create(
            order=order, service=service, quantity=quantity, unit_price=Decimal(price)
        )

    def planned(self, order):
        order.refresh_from_db()
        return order.planned_at


class ClosingDatesTests(TriggerTestBase):
    def test_completed_at_is_set_when_status_becomes_completed(self):
        order = self.make_order()
        order.refresh_from_db()
        self.assertIsNone(order.completed_at)
        order.status = Order.Status.COMPLETED
        order.save()
        order.refresh_from_db()
        self.assertIsNotNone(order.completed_at)
        self.assertGreaterEqual(order.completed_at, order.accepted_at)
        self.assertIsNone(order.canceled_at)

    def test_canceled_at_is_set_when_status_becomes_canceled(self):
        order = self.make_order()
        order.status = Order.Status.CANCELED
        order.save()
        order.refresh_from_db()
        self.assertIsNotNone(order.canceled_at)
        self.assertIsNone(order.completed_at)

    def test_dates_are_cleared_when_status_returns_to_accepted(self):
        order = self.make_order()
        order.status = Order.Status.COMPLETED
        order.save()
        order.refresh_from_db()
        order.status = Order.Status.ACCEPTED
        order.save()
        order.refresh_from_db()
        self.assertIsNone(order.completed_at)
        self.assertIsNone(order.canceled_at)

    def test_switching_between_completed_and_canceled_moves_the_date(self):
        order = self.make_order(status="completed")
        order.refresh_from_db()
        self.assertIsNotNone(order.completed_at)
        order.status = Order.Status.CANCELED
        order.save()
        order.refresh_from_db()
        self.assertIsNone(order.completed_at)
        self.assertIsNotNone(order.canceled_at)

    def test_a_date_typed_by_hand_is_kept_on_status_change(self):
        order = self.make_order()
        manual = self.t0 + timedelta(hours=5)
        order.status = Order.Status.COMPLETED
        order.completed_at = manual
        order.save()
        order.refresh_from_db()
        self.assertEqual(order.completed_at, manual)

    def test_closing_date_can_be_edited_without_changing_the_status(self):
        order = self.make_order(status="completed")
        order.refresh_from_db()
        manual = self.t0 + timedelta(hours=7)
        order.completed_at = manual
        order.save()
        order.refresh_from_db()
        self.assertEqual(order.completed_at, manual)

    def test_order_can_be_created_already_completed_or_canceled(self):
        done = self.make_order(status="completed")
        canceled = self.make_order(status="canceled")
        done.refresh_from_db()
        canceled.refresh_from_db()
        self.assertIsNotNone(done.completed_at)
        self.assertIsNotNone(canceled.canceled_at)

    def test_completing_inside_a_long_transaction_does_not_break_the_check(self):
        """TestCase wraps the whole test in one transaction: now() would be in the past."""
        order = self.make_order(accepted_at=timezone.now())
        order.status = Order.Status.COMPLETED
        order.save()
        order.refresh_from_db()
        self.assertGreaterEqual(order.completed_at, order.accepted_at)


class PlannedDateTests(TriggerTestBase):
    def test_planned_equals_accepted_while_there_are_no_items(self):
        order = self.make_order()
        self.assertEqual(self.planned(order), self.t0)

    def test_planned_is_accepted_plus_total_duration(self):
        order = self.make_order()
        self.add_item(order, self.long, quantity=2)   # 4 hours
        self.add_item(order, self.short, quantity=3)  # 1.5 hours
        self.assertEqual(self.planned(order), self.t0 + timedelta(hours=5, minutes=30))

    def test_changing_quantity_recalculates_planned(self):
        order = self.make_order()
        item = self.add_item(order, self.long, quantity=1)
        self.assertEqual(self.planned(order), self.t0 + timedelta(hours=2))
        item.quantity = 5
        item.save()
        self.assertEqual(self.planned(order), self.t0 + timedelta(hours=10))

    def test_deleting_an_item_recalculates_planned(self):
        order = self.make_order()
        self.add_item(order, self.long, quantity=1)
        extra = self.add_item(order, self.short, quantity=2)
        self.assertEqual(self.planned(order), self.t0 + timedelta(hours=3))
        extra.delete()
        self.assertEqual(self.planned(order), self.t0 + timedelta(hours=2))

    def test_deleting_the_last_item_returns_planned_to_accepted(self):
        order = self.make_order()
        item = self.add_item(order, self.long)
        item.delete()
        self.assertEqual(self.planned(order), self.t0)

    def test_moving_an_item_recalculates_both_orders(self):
        first, second = self.make_order(), self.make_order()
        item = self.add_item(first, self.long)
        item.order = second
        item.save()
        self.assertEqual(self.planned(first), self.t0)
        self.assertEqual(self.planned(second), self.t0 + timedelta(hours=2))

    def test_changing_the_service_duration_does_not_touch_existing_orders(self):
        order = self.make_order()
        self.add_item(order, self.long)
        self.long.estimated_duration = timedelta(hours=10)
        self.long.save()
        self.assertEqual(self.planned(order), self.t0 + timedelta(hours=2))

    def test_changing_the_accepted_date_recalculates_planned(self):
        order = self.make_order()
        self.add_item(order, self.long)  # 2 hours
        order.refresh_from_db()
        new_accepted = self.t0 + timedelta(days=1)
        order.accepted_at = new_accepted
        order.save()
        self.assertEqual(self.planned(order), new_accepted + timedelta(hours=2))

    def test_a_planned_date_typed_by_hand_is_kept(self):
        order = self.make_order()
        self.add_item(order, self.long)
        order.refresh_from_db()
        manual = self.t0 + timedelta(days=7)
        order.planned_at = manual
        order.save()
        self.assertEqual(self.planned(order), manual)

    def test_manual_planned_wins_when_the_accepted_date_changes_at_the_same_time(self):
        order = self.make_order()
        self.add_item(order, self.long)
        order.refresh_from_db()
        manual = self.t0 + timedelta(days=9)
        order.accepted_at = self.t0 + timedelta(days=1)
        order.planned_at = manual
        order.save()
        self.assertEqual(self.planned(order), manual)

    def test_manual_planned_lives_until_the_items_change(self):
        order = self.make_order()
        item = self.add_item(order, self.long)
        order.refresh_from_db()
        order.planned_at = self.t0 + timedelta(days=7)
        order.save()
        item.quantity = 2
        item.save()
        self.assertEqual(self.planned(order), self.t0 + timedelta(hours=4))

    def test_stale_orm_object_with_empty_planned_keeps_the_stored_value(self):
        order = self.make_order()
        self.add_item(order, self.long)
        # `order` was created before the items: its planned_at in memory is None
        self.assertIsNone(order.planned_at)
        order.description = "changed"
        order.save()
        self.assertEqual(self.planned(order), self.t0 + timedelta(hours=2))

    def test_trigger_is_applied_for_a_status_change_too(self):
        order = self.make_order()
        self.add_item(order, self.long)
        order.refresh_from_db()
        order.status = Order.Status.COMPLETED
        order.save()
        order.refresh_from_db()
        self.assertEqual(order.planned_at, self.t0 + timedelta(hours=2))


class IndexTests(TestCase):
    def indexes(self):
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public'"
            )
            return dict(cursor.fetchall())

    def test_partial_indexes_exist_with_their_conditions(self):
        indexes = self.indexes()
        expected = {
            "orders_active_planned_idx": "status",
            "orders_completed_at_idx": "status",
            "archived_completed_at_idx": "completed_at IS NOT NULL",
            "archived_canceled_at_idx": "canceled_at IS NOT NULL",
        }
        for name, fragment in expected.items():
            with self.subTest(index=name):
                self.assertIn(name, indexes)
                self.assertIn("WHERE", indexes[name])
                self.assertIn(fragment, indexes[name])

    def test_service_name_index_for_archived_items_exists(self):
        self.assertIn("archived_items_name_idx", self.indexes())
