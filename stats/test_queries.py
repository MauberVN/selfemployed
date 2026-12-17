"""The SQL views and functions of the statistics, checked on a known data set and against an
independent calculation in Python on generated data."""

from datetime import date, timedelta
from decimal import Decimal

from django.core.management import call_command
from django.db import connection
from django.test import TestCase
from django.utils import timezone

from orders import rules
from orders.models import ArchivedOrder, ArchivedOrderItem, Order, OrderItem

from . import queries
from .periods import Period
from .sample_data import at, build_dataset

NOVEMBER = Period(date(2026, 11, 1), date(2026, 11, 30))


class KnownDataTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.orders = build_dataset()

    # ---- summary
    def test_income_counts_live_and_archive_by_completion_date_in_local_time(self):
        s = queries.summary(NOVEMBER)
        # O1 200 + O2 200 + O3 50 + O4 50 + O8 100 + O10 100 + AO1 130
        self.assertEqual(s.income, Decimal("830"))
        self.assertEqual(s.completed_count, 7)

    def test_boundaries_follow_the_local_time_zone_not_utc(self):
        # O9 was completed at 2026-12-01 00:00 Minsk (= 2026-11-30 21:00 UTC): December.
        # O10 was completed at 2026-11-01 00:30 Minsk (= 2026-10-31 21:30 UTC): November.
        december = queries.summary(Period(date(2026, 12, 1), date(2026, 12, 31)))
        self.assertEqual((december.income, december.completed_count), (Decimal("100"), 1))
        october = queries.summary(Period(date(2026, 10, 1), date(2026, 10, 31)))
        self.assertEqual(october.completed_count, 0)

    def test_average_check_and_average_duration(self):
        s = queries.summary(NOVEMBER)
        self.assertEqual(round(s.avg_check, 4), round(Decimal(830) / 7, 4))
        closed = [
            (self.orders[k].completed_at - self.orders[k].accepted_at) for k in ("O1", "O2", "O3", "O4", "O8", "O10", "AO1")
        ]
        expected = sum(closed, timedelta()) / 7
        self.assertAlmostEqual(s.avg_duration.total_seconds(), expected.total_seconds(), delta=1)

    def test_in_time_uses_the_deadline_rule(self):
        s = queries.summary(NOVEMBER)
        # late: O1 (planned 10-29), O4 (no deadline, finished the next day)
        self.assertEqual(s.in_time_count, 5)
        self.assertAlmostEqual(float(s.in_time_share), 5 / 7)

    def test_status_counts(self):
        s = queries.summary(NOVEMBER)
        # accepted in November: O2 O3 O4 O5 O6 O8 O9 AO1 AO2 (O1 and O10 were accepted in October)
        self.assertEqual(s.accepted_count, 9)
        self.assertEqual(s.canceled_count, 2)  # O5 and AO2
        self.assertEqual(s.closed_count, 9)
        self.assertAlmostEqual(float(s.canceled_share), 2 / 9)

    def test_empty_period(self):
        s = queries.summary(Period(date(2020, 1, 1), date(2020, 1, 31)))
        self.assertEqual((s.income, s.completed_count, s.accepted_count, s.canceled_count), (Decimal("0"), 0, 0, 0))
        self.assertIsNone(s.avg_check)
        self.assertIsNone(s.avg_duration)
        self.assertIsNone(s.in_time_share)
        self.assertIsNone(s.canceled_share)

    def test_total_income_of_all_time(self):
        self.assertEqual(queries.total_income(), Decimal("930"))  # November 830 + O9 in December 100

    # ---- months
    def test_monthly_returns_every_month_including_empty_ones(self):
        rows = queries.monthly(date(2026, 9, 1), date(2026, 12, 1))
        self.assertEqual([r.month for r in rows], [date(2026, 9, 1), date(2026, 10, 1), date(2026, 11, 1), date(2026, 12, 1)])
        self.assertEqual([r.income for r in rows], [Decimal("0"), Decimal("0"), Decimal("830"), Decimal("100")])
        self.assertEqual([r.completed_count for r in rows], [0, 0, 7, 1])

    def test_monthly_accepts_any_day_of_the_month(self):
        rows = queries.monthly(date(2026, 11, 17), date(2026, 11, 3))
        self.assertEqual([(r.month, r.income) for r in rows], [(date(2026, 11, 1), Decimal("830"))])

    # ---- services
    def test_services_group_live_and_archive_by_name(self):
        rows = {r.name: r for r in queries.services(NOVEMBER)}
        self.assertEqual(set(rows), {"Диагностика", "Консультация", "Старая услуга"})
        self.assertEqual((rows["Диагностика"].revenue, rows["Диагностика"].orders_count, rows["Диагностика"].units), (Decimal("600"), 5, 6))
        self.assertEqual((rows["Консультация"].revenue, rows["Консультация"].orders_count, rows["Консультация"].units), (Decimal("200"), 3, 4))
        self.assertEqual((rows["Старая услуга"].revenue, rows["Старая услуга"].orders_count), (Decimal("30"), 1))

    def test_top_lists_are_sorted_descending_with_stable_ties(self):
        rows = queries.services(NOVEMBER)
        self.assertEqual([r.name for r in queries.top_by_revenue(rows, 8)], ["Диагностика", "Консультация", "Старая услуга"])
        self.assertEqual([r.name for r in queries.top_by_orders(rows, 8)], ["Диагностика", "Консультация", "Старая услуга"])
        self.assertEqual(len(queries.top_by_revenue(rows, 2)), 2)

    def test_canceled_orders_do_not_count_in_services(self):
        # O5 and AO2 are canceled and contain "Диагностика": 5 orders, not 7
        rows = {r.name: r for r in queries.services(NOVEMBER)}
        self.assertEqual(rows["Диагностика"].orders_count, 5)

    # ---- the rule is the same in SQL and in Python
    def test_sql_and_python_agree_on_finished_in_time(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT source, order_id, finished_in_time FROM v_completed_orders")
            sql = {(source, order_id): flag for source, order_id, flag in cursor.fetchall()}
        self.assertEqual(len(sql), 8)  # 7 in November + O9
        for key, order in self.orders.items():
            if order.completed_at is None:
                continue
            source = "archive" if isinstance(order, ArchivedOrder) else "live"
            expected = rules.finished_in_time(order.accepted_at, order.planned_at, order.completed_at)
            self.assertEqual(sql[(source, order.pk)], expected, key)

    def test_earliest_order_date(self):
        self.assertEqual(queries.earliest_order_date(), date(2026, 10, 28))

    def test_earliest_order_date_without_orders(self):
        Order.objects.all().delete()
        ArchivedOrder.objects.all().delete()
        self.assertIsNone(queries.earliest_order_date())


class AgainstPythonTests(TestCase):
    """Generated data: the database figures must equal an independent calculation in Python."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", orders=250, months=10, seed=7, verbosity=0)

    def python_figures(self, period):
        """Income and counts from the ORM, through Python loops (no views, no functions)."""
        start, end = period.start_at, period.end_at
        income = Decimal("0")
        completed = in_time = 0
        items = {}
        for o in Order.objects.filter(status="completed", completed_at__gte=start, completed_at__lt=end):
            total = sum(i.quantity * i.unit_price for i in o.items.all())
            income += total
            completed += 1
            in_time += rules.finished_in_time(o.accepted_at, o.planned_at, o.completed_at)
            for i in o.items.select_related("service"):
                items[i.service.name] = items.get(i.service.name, Decimal(0)) + i.quantity * i.unit_price
        for a in ArchivedOrder.objects.filter(completed_at__gte=start, completed_at__lt=end):
            total = sum(i.quantity * i.unit_price for i in a.items.all())
            income += total
            completed += 1
            in_time += rules.finished_in_time(a.accepted_at, a.planned_at, a.completed_at)
            for i in a.items.all():
                items[i.service_name] = items.get(i.service_name, Decimal(0)) + i.quantity * i.unit_price
        canceled = (
            Order.objects.filter(status="canceled", canceled_at__gte=start, canceled_at__lt=end).count()
            + ArchivedOrder.objects.filter(canceled_at__gte=start, canceled_at__lt=end).count()
        )
        accepted = (
            Order.objects.filter(accepted_at__gte=start, accepted_at__lt=end).count()
            + ArchivedOrder.objects.filter(accepted_at__gte=start, accepted_at__lt=end).count()
        )
        return income, completed, in_time, canceled, accepted, items

    def test_summary_and_services_match_python(self):
        today = timezone.localdate()
        periods = [
            Period(today - timedelta(days=30), today),
            Period(today - timedelta(days=120), today - timedelta(days=60)),
            Period(date(2000, 1, 1), today),
        ]
        for period in periods:
            with self.subTest(period=period):
                income, completed, in_time, canceled, accepted, items = self.python_figures(period)
                s = queries.summary(period)
                self.assertEqual(s.income, income)
                self.assertEqual((s.completed_count, s.in_time_count, s.canceled_count, s.accepted_count),
                                 (completed, in_time, canceled, accepted))
                self.assertEqual({r.name: r.revenue for r in queries.services(period)}, items)

    def test_monthly_sums_equal_the_total(self):
        today = timezone.localdate()
        rows = queries.monthly(date(today.year - 2, 1, 1), today)
        everything = queries.total_income()
        self.assertEqual(sum(r.income for r in rows), everything)
        self.assertGreater(everything, 0)
