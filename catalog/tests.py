from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.test import TestCase

from .models import Service


class ServiceConstraintTests(TestCase):
    def test_defaults(self):
        service = Service.objects.create(name="Логотип", price=Decimal("150.00"))
        service.refresh_from_db()
        self.assertEqual(service.estimated_duration, timedelta(0))
        self.assertTrue(service.is_active)

    def test_name_must_be_unique(self):
        Service.objects.create(name="Логотип", price=Decimal("1"))
        with self.assertRaises(IntegrityError), transaction.atomic():
            Service.objects.create(name="Логотип", price=Decimal("2"))

    def test_price_cannot_be_negative(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Service.objects.create(name="Скидка", price=Decimal("-0.01"))

    def test_duration_cannot_be_negative(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Service.objects.create(
                name="Отрицательная", price=Decimal("1"), estimated_duration=timedelta(hours=-1)
            )

    def test_zero_price_and_zero_duration_are_allowed(self):
        Service.objects.create(name="Консультация", price=Decimal("0"), estimated_duration=timedelta(0))
