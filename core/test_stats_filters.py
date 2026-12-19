from datetime import timedelta
from decimal import Decimal

from django.test import SimpleTestCase, TestCase

from core.templatetags.ui import duration_avg, percent

NBSP = "\u00a0"


class PercentTests(TestCase):
    def test_values(self):
        self.assertEqual(percent(Decimal("0.875")), f"87,5{NBSP}%")
        self.assertEqual(percent(Decimal("1")), f"100{NBSP}%")
        self.assertEqual(percent(Decimal("0")), f"0{NBSP}%")
        self.assertEqual(percent(Decimal(5) / Decimal(7)), f"71,4{NBSP}%")
        self.assertEqual(percent(0.5), f"50{NBSP}%")

    def test_rounds_half_up_to_one_decimal(self):
        self.assertEqual(percent(Decimal("0.12345")), f"12,3{NBSP}%")
        self.assertEqual(percent(Decimal("0.0005")), f"0,1{NBSP}%")

    def test_nothing_is_a_dash(self):
        self.assertEqual(percent(None), "—")
        self.assertEqual(percent(""), "—")
        self.assertEqual(percent("n/a"), "—")


class DurationAvgTests(SimpleTestCase):
    def test_none_is_a_dash(self):
        self.assertEqual(duration_avg(None), "—")

    def test_very_short_is_worded(self):
        self.assertEqual(duration_avg(timedelta(seconds=20)), "меньше минуты")
        self.assertEqual(duration_avg(timedelta(0)), "меньше минуты")

    def test_normal_values_use_the_duration_format(self):
        self.assertEqual(duration_avg(timedelta(days=2, hours=3, minutes=5)), f"2{NBSP}д 3{NBSP}ч 5{NBSP}мин")
