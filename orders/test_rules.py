from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase, TestCase

from catalog.models import Service
from clients.models import Client

from . import rules
from .models import Order
from .services import OrderItemData, create_order

MINSK = ZoneInfo("Europe/Minsk")


def at(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=MINSK)


class RuleFunctionTests(SimpleTestCase):
    now = at(16, 12)

    def test_no_deadline_is_detected(self):
        self.assertTrue(rules.has_no_deadline(at(16, 9), at(16, 9)))
        self.assertFalse(rules.has_no_deadline(at(16, 9), at(16, 10)))
        self.assertFalse(rules.has_no_deadline(None, at(16, 10)))

    def test_with_deadline_compares_moments(self):
        self.assertTrue(rules.is_overdue("accepted", at(16, 9), at(16, 11), self.now))
        self.assertFalse(rules.is_overdue("accepted", at(16, 9), at(16, 12), self.now))  # exactly now
        self.assertFalse(rules.is_overdue("accepted", at(16, 9), at(16, 13), self.now))

    def test_without_deadline_compares_days(self):
        # accepted and "planned" earlier today: not overdue until the day is over
        self.assertFalse(rules.is_overdue("accepted", at(16, 8), at(16, 8), self.now))
        self.assertTrue(rules.is_overdue("accepted", at(15, 23, 59), at(15, 23, 59), self.now))
        self.assertTrue(rules.is_overdue("accepted", at(16, 8), at(16, 8), at(17, 0, 1)))

    def test_day_boundary_is_in_the_local_time_zone(self):
        # 21:30 UTC on the 15th is already 00:30 of the 16th in Minsk
        accepted = datetime(2026, 12, 15, 21, 30, tzinfo=ZoneInfo("UTC"))
        self.assertFalse(rules.is_overdue("accepted", accepted, accepted, at(16, 12)))

    def test_only_accepted_orders_can_be_overdue(self):
        for status in ("completed", "canceled"):
            self.assertFalse(rules.is_overdue(status, at(10, 9), at(10, 11), self.now))

    def test_finished_in_time(self):
        self.assertTrue(rules.finished_in_time(at(16, 9), at(16, 11), at(16, 11)))
        self.assertFalse(rules.finished_in_time(at(16, 9), at(16, 11), at(16, 11, 1)))
        # no deadline: the same day is in time, the next day is late
        self.assertTrue(rules.finished_in_time(at(16, 9), at(16, 9), at(16, 23, 59)))
        self.assertFalse(rules.finished_in_time(at(16, 9), at(16, 9), at(17, 0, 1)))


class RuleDatabaseTests(TestCase):
    """The SQL filter must give the same answer as the Python function."""

    def test_filter_and_function_agree(self):
        now = at(16, 12)
        client = Client.objects.create(phone="+375291234567")
        hour = Service.objects.create(name="Час", price=Decimal("10"), estimated_duration=timedelta(hours=1))
        none = Service.objects.create(name="Без срока", price=Decimal("10"), estimated_duration=timedelta(hours=1))
        cases = [
            (hour, at(16, 10)),  # planned 11:00, passed
            (hour, at(16, 11)),  # planned 12:00 = now, not passed
            (hour, at(16, 11, 30)),  # planned 12:30, in the future
            (none, at(16, 8)),  # no deadline, same day
            (none, at(15, 23, 59)),  # no deadline, yesterday
            (none, at(14, 9)),  # no deadline, long ago
        ]
        # no deadline = the planned date was set by hand to the accepted date (a service always has a duration)
        orders = [
            create_order(
                client, [OrderItemData(s, 1)], accepted_at=a, planned_at=a if s is none else None
            )
            for s, a in cases
        ]
        done = create_order(client, [OrderItemData(none, 1)], accepted_at=at(10, 9), planned_at=at(10, 9))
        Order.objects.filter(pk=done.pk).update(status="completed")

        by_sql = set(Order.objects.filter(rules.overdue_q(now)).values_list("pk", flat=True))
        by_python = {
            o.pk for o in Order.objects.all() if rules.is_overdue(o.status, o.accepted_at, o.planned_at, now)
        }
        self.assertEqual(by_sql, by_python)
        self.assertEqual(by_sql, {orders[0].pk, orders[4].pk, orders[5].pk})
