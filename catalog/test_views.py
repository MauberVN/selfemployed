from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from clients.models import Client
from orders.services import OrderItemData, create_order

from .forms import ServiceForm
from .models import Service

User = get_user_model()


class LoggedInTestCase(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("owner", password="river-stone-2026")
        self.client.force_login(self.owner)


class ServiceFormTests(TestCase):
    def data(self, **extra):
        data = {"name": "Логотип", "price": "150,50", "days": "", "hours": "1", "minutes": "", "is_active": "on"}
        data.update(extra)
        return data

    def test_decimal_comma_and_dot_are_accepted(self):
        for price in ("150,50", "150.50"):
            with self.subTest(price=price):
                form = ServiceForm(self.data(price=price, name=price))
                self.assertTrue(form.is_valid(), form.errors)
                self.assertEqual(form.cleaned_data["price"], Decimal("150.50"))

    def test_duration_is_combined(self):
        form = ServiceForm(self.data(days="1", hours="2", minutes="30"))
        self.assertTrue(form.is_valid(), form.errors)
        service = form.save()
        self.assertEqual(service.estimated_duration, timedelta(days=1, hours=2, minutes=30))

    def test_an_empty_or_zero_duration_is_refused(self):
        for values in ({"hours": ""}, {"days": "0", "hours": "0", "minutes": "0"}):
            with self.subTest(values=values):
                form = ServiceForm(self.data(**values))
                self.assertFalse(form.is_valid())
                self.assertEqual(form.duration_errors, ["Укажите длительность: не меньше одной минуты."])

    def test_one_minute_is_enough(self):
        form = ServiceForm(self.data(hours="", minutes="1"))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().estimated_duration, timedelta(minutes=1))

    def test_invalid_values(self):
        for field, value in [("price", "-1"), ("price", "abc"), ("hours", "24"), ("minutes", "60"), ("days", "-1")]:
            with self.subTest(field=field, value=value):
                self.assertFalse(ServiceForm(self.data(**{field: value})).is_valid())

    def test_initial_values_from_instance(self):
        service = Service.objects.create(name="X", price=1, estimated_duration=timedelta(days=2, hours=3, minutes=15))
        form = ServiceForm(instance=service)
        self.assertEqual((form.initial["days"], form.initial["hours"], form.initial["minutes"]), (2, 3, 15))

    def test_name_uniqueness_message(self):
        Service.objects.create(name="Логотип", price=1, estimated_duration=timedelta(hours=1))
        form = ServiceForm(self.data())
        self.assertFalse(form.is_valid())
        self.assertIn("Услуга с таким названием уже есть.", form.errors["name"])


class ServiceCrudTests(LoggedInTestCase):
    def test_create_and_edit(self):
        response = self.client.post(
            reverse("catalog:create"),
            {"name": "  Сайт  ", "price": "500", "days": "3", "hours": "0", "minutes": "0", "is_active": "on"},
        )
        self.assertRedirects(response, reverse("catalog:list"))
        service = Service.objects.get()
        self.assertEqual(service.name, "Сайт")
        self.assertEqual(service.estimated_duration, timedelta(days=3))
        self.assertTrue(service.is_active)
        self.client.post(
            reverse("catalog:edit", args=[service.pk]), {"name": "Сайт", "price": "600", "days": "2", "hours": "0", "minutes": "0"}
        )
        service.refresh_from_db()
        self.assertEqual(service.price, Decimal("600.00"))
        self.assertFalse(service.is_active)  # an unchecked box means inactive
        self.assertEqual(service.estimated_duration, timedelta(days=2))

    def test_the_page_says_that_the_duration_is_needed(self):
        response = self.client.post(
            reverse("catalog:create"), {"name": "Сайт", "price": "500", "days": "", "hours": "", "minutes": ""}
        )
        self.assertContains(response, "Укажите длительность: не меньше одной минуты.", count=1)
        self.assertNotContains(response, "(необязательно)")  # nothing optional in the duration group

    def test_new_service_form_is_active_by_default(self):
        response = self.client.get(reverse("catalog:create"))
        self.assertContains(response, 'name="is_active"')
        self.assertTrue(response.context["form"]["is_active"].value())

    def test_toggle_active(self):
        service = Service.objects.create(name="Сайт", price=1, estimated_duration=timedelta(hours=1))
        self.client.post(reverse("catalog:toggle", args=[service.pk]))
        service.refresh_from_db()
        self.assertFalse(service.is_active)
        self.client.post(reverse("catalog:toggle", args=[service.pk]))
        service.refresh_from_db()
        self.assertTrue(service.is_active)

    def test_toggle_ignores_foreign_redirect(self):
        service = Service.objects.create(name="Сайт", price=1, estimated_duration=timedelta(hours=1))
        response = self.client.post(reverse("catalog:toggle", args=[service.pk]), {"next": "https://evil.example/"})
        self.assertRedirects(response, reverse("catalog:list"))

    def test_toggle_requires_post(self):
        service = Service.objects.create(name="Сайт", price=1, estimated_duration=timedelta(hours=1))
        self.assertEqual(self.client.get(reverse("catalog:toggle", args=[service.pk])).status_code, 405)

    def test_delete_unused_service(self):
        service = Service.objects.create(name="Сайт", price=1, estimated_duration=timedelta(hours=1))
        url = reverse("catalog:delete", args=[service.pk])
        self.assertContains(self.client.get(url), "не используется ни в одном заказе")
        self.assertRedirects(self.client.post(url), reverse("catalog:list"))
        self.assertFalse(Service.objects.exists())

    def test_used_service_cannot_be_deleted(self):
        service = Service.objects.create(name="Сайт", price=1, estimated_duration=timedelta(hours=1))
        create_order(Client.objects.create(phone="+375291234567"), [OrderItemData(service, 1)])
        url = reverse("catalog:delete", args=[service.pk])
        self.assertContains(self.client.get(url), "Позиций заказов с этой услугой: 1")
        self.client.post(url)
        self.assertTrue(Service.objects.exists())


class ServiceListTests(LoggedInTestCase):
    def setUp(self):
        super().setUp()
        self.logo = Service.objects.create(name="Логотип", price=Decimal("150"), estimated_duration=timedelta(hours=2))
        self.site = Service.objects.create(name="Сайт", price=Decimal("1250"), is_active=False, estimated_duration=timedelta(hours=1))

    def names(self, response):
        return [s.name for s in response.context["page_obj"]]

    def test_list_shows_price_and_duration(self):
        response = self.client.get(reverse("catalog:list"))
        self.assertEqual(self.names(response), ["Логотип", "Сайт"])
        self.assertContains(response, "1\u00a0250,00\u00a0Br")
        self.assertContains(response, "2\u00a0ч")

    def test_filters(self):
        self.assertEqual(self.names(self.client.get(reverse("catalog:list"), {"f": "active"})), ["Логотип"])
        self.assertEqual(self.names(self.client.get(reverse("catalog:list"), {"f": "inactive"})), ["Сайт"])
        self.assertEqual(self.names(self.client.get(reverse("catalog:list"), {"q": "лого"})), ["Логотип"])

    def test_usage_counter(self):
        create_order(Client.objects.create(phone="+375291234567"), [OrderItemData(self.logo, 1)])
        response = self.client.get(reverse("catalog:list"))
        self.assertEqual({s.name: s.used_in for s in response.context["page_obj"]}, {"Логотип": 1, "Сайт": 0})

    def test_empty_state(self):
        Service.objects.all().delete()
        self.assertContains(self.client.get(reverse("catalog:list")), "Услуг пока нет.")
