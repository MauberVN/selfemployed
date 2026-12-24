from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, connection, transaction
from django.test import TestCase
from django.utils import timezone

from catalog.models import Service
from clients.models import Client

from .models import ArchivedOrder, Order, OrderItem


class OrderNeedsItemsTests(TestCase):
    """The database itself refuses an order without services (migration 0007)."""

    def setUp(self):
        self.client_obj = Client.objects.create(phone="+375291234567")
        self.service = Service.objects.create(name="Логотип", price=Decimal("1"), estimated_duration=timedelta(hours=1))

    def make_order(self):
        order = Order.objects.create(client=self.client_obj)
        OrderItem.objects.create(order=order, service=self.service, quantity=1, unit_price=Decimal("1"))
        return order

    def assert_refused(self, action):
        with self.assertRaises(IntegrityError), transaction.atomic():
            action()
            connection.check_constraints()  # what a commit does

    def test_an_order_without_services_is_refused(self):
        self.assert_refused(lambda: Order.objects.create(client=self.client_obj))

    def test_the_last_service_cannot_be_removed(self):
        order = self.make_order()
        connection.check_constraints()
        self.assert_refused(lambda: order.items.all().delete())

    def test_a_whole_order_can_be_deleted(self):
        self.make_order().delete()
        connection.check_constraints()
        self.assertFalse(Order.objects.exists())

    def test_an_archived_order_without_services_is_refused(self):
        now = timezone.now()
        self.assert_refused(lambda: ArchivedOrder.objects.create(accepted_at=now, planned_at=now, completed_at=now))
