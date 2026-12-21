from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from core.templatetags.ui import currency, display_name, duration, icon, money, phone, status_pill

NBSP = "\u00a0"


class MoneyFilterTests(TestCase):
    def test_thousands_and_decimal_comma(self):
        self.assertEqual(money(Decimal("1250")), f"1{NBSP}250,00{NBSP}Br")

    def test_small_and_large_amounts(self):
        self.assertEqual(money(Decimal("0")), f"0,00{NBSP}Br")
        self.assertEqual(money(Decimal("12.5")), f"12,50{NBSP}Br")
        self.assertEqual(money(Decimal("1234567.891")), f"1{NBSP}234{NBSP}567,89{NBSP}Br")

    def test_negative_and_missing(self):
        self.assertEqual(money(Decimal("-5")), f"−5,00{NBSP}Br")
        self.assertEqual(money(None), "—")
        self.assertEqual(money("abc"), "—")


class PhoneFilterTests(SimpleTestCase):
    def test_readable_format(self):
        self.assertEqual(phone("+375291234567"), f"+375{NBSP}29{NBSP}123-45-67")

    def test_unexpected_value_unchanged(self):
        self.assertEqual(phone("12345"), "12345")
        self.assertEqual(phone(None), "")


class DurationFilterTests(SimpleTestCase):
    def test_parts(self):
        value = timedelta(days=1, hours=2, minutes=30)
        self.assertEqual(duration(value), f"1{NBSP}д 2{NBSP}ч 30{NBSP}мин")

    def test_zero(self):
        self.assertEqual(duration(timedelta(0)), "—")
        self.assertEqual(duration(None), "—")


class StatusPillTests(SimpleTestCase):
    def make(self, status, planned_delta):
        labels = {"accepted": "Принят", "completed": "Завершён", "canceled": "Отменён"}
        return SimpleNamespace(
            status=status,
            planned_at=timezone.now() + planned_delta,
            get_status_display=lambda: labels[status],
        )

    def test_plain_statuses(self):
        self.assertIn("status-accepted", status_pill(self.make("accepted", timedelta(days=1))))
        self.assertIn("status-completed", status_pill(self.make("completed", timedelta(days=-1))))
        self.assertIn("status-canceled", status_pill(self.make("canceled", timedelta(days=-1))))

    def test_overdue_only_for_accepted_orders(self):
        late = status_pill(self.make("accepted", timedelta(days=-1)))
        self.assertNotIn("status-overdue", late)  # the pill keeps the look of the status
        self.assertIn("status-accepted", late)
        # the status itself is not replaced: the word stays "Принят", the colour and the note show the delay
        self.assertIn("Принят", late)
        self.assertNotIn("Просрочен", late)
        self.assertIn("срок прошёл", late)


class IconTests(SimpleTestCase):
    def test_icon_uses_local_sprite(self):
        html = str(icon("pencil"))
        self.assertIn("vendor/bootstrap-icons/bootstrap-icons.svg#pencil", html)
        self.assertIn('aria-hidden="true"', html)


class DisplayNameTests(SimpleTestCase):
    def test_name_wins(self):
        self.assertEqual(display_name(SimpleNamespace(name="Иван", phone="+375291234567")), "Иван")

    def test_formatted_phone_instead_of_an_empty_name(self):
        self.assertEqual(
            display_name(SimpleNamespace(name="", phone="+375291234567")), f"+375{NBSP}29{NBSP}123-45-67"
        )


class CurrencyTagTests(TestCase):
    def test_currency_sign(self):
        self.assertEqual(currency(), "Br")
