from datetime import timedelta
from io import StringIO

from django.core.management import CommandError, call_command
from django.db import connection
from django.db.models import F
from django.test import TestCase
from django.utils import timezone

from catalog.models import Service
from clients.models import Client
from orders import rules
from orders.models import ArchivedOrder, ArchivedOrderItem, Order


def run(**options):
    out = StringIO()
    call_command("seed_demo", stdout=out, **options)
    return out.getvalue()


class SeedDemoTests(TestCase):
    def test_creates_the_requested_number_of_orders(self):
        text = run(orders=60, months=6, seed=1)
        self.assertIn("60 orders", text)
        self.assertEqual(Order.objects.count() + ArchivedOrder.objects.count(), 60)
        self.assertGreaterEqual(Service.objects.count(), 10)
        self.assertGreaterEqual(Client.objects.count(), 20)

    def test_refuses_a_database_with_data_and_changes_nothing(self):
        Client.objects.create(phone="+375291234567")
        with self.assertRaises(CommandError):
            run(orders=10)
        self.assertEqual(Order.objects.count(), 0)

    def test_force_adds_data_to_a_database_with_data(self):
        Client.objects.create(phone="+375291234567")
        run(orders=10, force=True)
        self.assertEqual(Order.objects.count() + ArchivedOrder.objects.count(), 10)

    def test_same_seed_gives_the_same_data(self):
        run(orders=40, months=6, seed=5)
        first = sorted(Order.objects.values_list("status", "client__phone"))
        Order.objects.all().delete()
        ArchivedOrder.objects.all().delete()
        Client.objects.all().delete()
        Service.objects.all().delete()
        run(orders=40, months=6, seed=5)
        self.assertEqual(first, sorted(Order.objects.values_list("status", "client__phone")))

    def test_dates_are_consistent_and_planned_dates_come_from_the_triggers(self):
        run(orders=80, months=8, seed=2)
        for order in Order.objects.all():
            self.assertGreaterEqual(order.planned_at, order.accepted_at)
            self.assertEqual(order.status == "completed", order.completed_at is not None)
        self.assertTrue(Order.objects.filter(status="accepted").exists())

    def test_archive_holds_no_personal_data(self):
        run(orders=200, months=10, seed=3)
        self.assertGreater(ArchivedOrder.objects.count(), 0)
        self.assertGreater(ArchivedOrderItem.objects.count(), 0)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'archived_orders'"
            )
            columns = {row[0] for row in cursor.fetchall()}
        self.assertNotIn("client_id", columns)
        self.assertNotIn("description", columns)

    def test_rejects_nonsense_arguments(self):
        with self.assertRaises(CommandError):
            run(orders=0)

    def test_quiet_mode_prints_nothing(self):
        self.assertEqual(run(orders=5, months=2, verbosity=0), "")

    def test_default_set_shows_every_state(self):
        run(seed=7)
        self.assertEqual(Order.objects.count(), 90)
        self.assertEqual(ArchivedOrder.objects.count(), 1110)
        # the working orders are numbered without gaps
        self.assertEqual(sorted(Order.objects.values_list("pk", flat=True)), list(range(1, 91)))
        for status in Order.Status.values:  # also closed ones that are not archived yet
            self.assertTrue(Order.objects.filter(status=status).exists(), status)
        self.assertGreaterEqual(Order.objects.filter(rules.overdue_q()).count(), 3)
        tomorrow = timezone.localdate() + timedelta(days=1)
        self.assertGreaterEqual(Order.objects.filter(status="accepted", planned_at__date=tomorrow).count(), 5)
        self.assertGreater(Client.objects.count(), 25)  # the lists have several pages
        self.assertGreater(Service.objects.count(), 25)
        self.assertTrue(Service.objects.filter(is_active=False, order_items__isnull=False).exists())
        self.assertTrue(Service.objects.filter(is_active=True, order_items__isnull=True).exists())
        self.assertTrue(Client.objects.filter(orders__isnull=True).exists())
        # a name that is left only in the archive
        names = set(Service.objects.values_list("name", flat=True))
        self.assertTrue(ArchivedOrderItem.objects.exclude(service_name__in=names).exists())

    def test_every_order_has_a_deadline(self):
        run(seed=7)
        for model in (Order, ArchivedOrder):
            self.assertFalse(model.objects.filter(planned_at__lte=F("accepted_at")).exists())

    def test_english_names(self):
        run(orders=60, months=6, lang="en", reset=True)
        self.assertTrue(Service.objects.filter(name="Screen replacement").exists())
        self.assertTrue(Client.objects.filter(name="Anna Kovalevsky").exists())

    def test_reset_replaces_the_data(self):
        run(orders=40, months=3)
        run(orders=30, months=3, reset=True)
        self.assertEqual(Order.objects.count() + ArchivedOrder.objects.count(), 30)
