from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from catalog.models import Service
from orders.models import ArchivedOrder, Order, OrderItem
from orders.services import OrderItemData, create_order

from .models import Client

User = get_user_model()


class LoggedInTestCase(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("owner", password="river-stone-2026")
        self.client.force_login(self.owner)


class ClientCreateEditTests(LoggedInTestCase):
    def test_create_normalizes_the_phone(self):
        response = self.client.post(
            reverse("clients:create"), {"phone": "8 029 123-45-67", "name": "  Иван   Петров "}
        )
        client = Client.objects.get()
        self.assertEqual(client.phone, "+375291234567")
        self.assertEqual(client.name, "Иван Петров")
        self.assertRedirects(response, reverse("clients:detail", args=[client.pk]))

    def test_name_is_optional(self):
        self.client.post(reverse("clients:create"), {"phone": "+375 33 111-22-33", "name": ""})
        client = Client.objects.get()
        self.assertEqual(client.name, "")
        self.assertEqual(str(client), "+375331112233")

    def test_invalid_phone_is_explained(self):
        response = self.client.post(reverse("clients:create"), {"phone": "12345", "name": ""})
        self.assertContains(response, "Не похоже на номер")
        self.assertFalse(Client.objects.exists())

    def test_duplicate_phone_offers_the_existing_client(self):
        existing = Client.objects.create(phone="+375291234567", name="Иван")
        response = self.client.post(reverse("clients:create"), {"phone": "+375 29 123-45-67", "name": "Другой"})
        self.assertContains(response, "Клиент с таким номером уже есть.")
        self.assertContains(response, reverse("clients:detail", args=[existing.pk]))
        self.assertEqual(Client.objects.count(), 1)

    def test_edit_keeps_own_phone_but_not_a_foreign_one(self):
        first = Client.objects.create(phone="+375291111111", name="Первый")
        Client.objects.create(phone="+375292222222", name="Второй")
        ok = self.client.post(reverse("clients:edit", args=[first.pk]), {"phone": "+375 29 111-11-11", "name": "Новое имя"})
        self.assertRedirects(ok, reverse("clients:detail", args=[first.pk]))
        first.refresh_from_db()
        self.assertEqual(first.name, "Новое имя")
        clash = self.client.post(reverse("clients:edit", args=[first.pk]), {"phone": "+375292222222", "name": "x"})
        self.assertContains(clash, "Клиент с таким номером уже есть.")
        first.refresh_from_db()
        self.assertEqual(first.phone, "+375291111111")

    def test_unknown_client_is_404(self):
        self.assertEqual(self.client.get(reverse("clients:edit", args=[999])).status_code, 404)


class ClientListTests(LoggedInTestCase):
    def setUp(self):
        super().setUp()
        self.ivan = Client.objects.create(phone="+375291234567", name="Иван")
        self.anna = Client.objects.create(phone="+375447654321", name="Анна")
        self.nameless = Client.objects.create(phone="+375331000000")
        service = Service.objects.create(name="Логотип", price=Decimal("100"))
        create_order(self.ivan, [OrderItemData(service, 1)])

    def names(self, response):
        return [str(c) for c in response.context["page_obj"]]

    def test_list_sorted_by_name_or_phone(self):
        response = self.client.get(reverse("clients:list"))
        self.assertEqual(self.names(response), ["+375331000000", "Анна", "Иван"])

    def test_search_by_name(self):
        response = self.client.get(reverse("clients:list"), {"q": "анн"})
        self.assertEqual(self.names(response), ["Анна"])

    def test_search_by_part_of_phone_in_any_format(self):
        response = self.client.get(reverse("clients:list"), {"q": "29 123"})
        self.assertEqual(self.names(response), ["Иван"])

    def test_filter_with_accepted_orders(self):
        response = self.client.get(reverse("clients:list"), {"f": "active"})
        self.assertEqual(self.names(response), ["Иван"])

    def test_filter_without_orders(self):
        response = self.client.get(reverse("clients:list"), {"f": "none"})
        self.assertEqual(self.names(response), ["+375331000000", "Анна"])

    def test_nothing_found_message(self):
        response = self.client.get(reverse("clients:list"), {"q": "нет такого"})
        self.assertContains(response, "Никого не нашли.")

    def test_empty_state(self):
        Order.objects.all().delete()
        Client.objects.all().delete()
        response = self.client.get(reverse("clients:list"))
        self.assertContains(response, "Клиентов пока нет.")

    def test_pagination(self):
        Client.objects.bulk_create([Client(phone=f"+3752900{i:05d}") for i in range(40)])
        response = self.client.get(reverse("clients:list"))
        self.assertEqual(len(response.context["page_obj"]), 25)
        self.assertContains(response, "Страница 1 из 2")


class ClientDetailTests(LoggedInTestCase):
    def test_orders_are_listed_with_totals_and_status(self):
        client = Client.objects.create(phone="+375291234567", name="Иван")
        service = Service.objects.create(name="Логотип", price=Decimal("150"), estimated_duration=timedelta(days=2))
        create_order(client, [OrderItemData(service, 2)])
        response = self.client.get(reverse("clients:detail", args=[client.pk]))
        self.assertContains(response, "300,00")
        self.assertContains(response, "status-accepted")

    def test_accepted_order_with_a_passed_planned_date_is_overdue(self):
        client = Client.objects.create(phone="+375291234567", name="Иван")
        service = Service.objects.create(name="Логотип", price=Decimal("150"), estimated_duration=timedelta(hours=1))
        create_order(client, [OrderItemData(service, 1)], accepted_at=timezone.now() - timedelta(days=2))
        response = self.client.get(reverse("clients:detail", args=[client.pk]))
        self.assertContains(response, "status-overdue")

    def test_client_without_orders(self):
        client = Client.objects.create(phone="+375291234567")
        response = self.client.get(reverse("clients:detail", args=[client.pk]))
        self.assertContains(response, "У этого клиента пока нет заказов.")


class ClientDeleteTests(LoggedInTestCase):
    def setUp(self):
        super().setUp()
        self.client_obj = Client.objects.create(phone="+375291234567", name="Иван")
        self.service = Service.objects.create(name="Логотип", price=Decimal("150"))

    def closed_order(self, status):
        order = create_order(self.client_obj, [OrderItemData(self.service, 1)])
        order.status = status
        order.save()
        return order

    def test_client_without_orders_is_just_deleted(self):
        url = reverse("clients:delete", args=[self.client_obj.pk])
        self.assertContains(self.client.get(url), "У клиента нет заказов")
        self.assertRedirects(self.client.post(url), reverse("clients:list"))
        self.assertFalse(Client.objects.exists())

    def test_archive_is_the_default_when_all_orders_are_closed(self):
        self.closed_order("completed")
        self.closed_order("canceled")
        url = reverse("clients:delete", args=[self.client_obj.pk])
        response = self.client.get(url)
        self.assertEqual(response.context["default_mode"], "archive")
        self.assertContains(response, "Удалить и сохранить в статистике")
        self.client.post(url, {"mode": "archive"})
        self.assertFalse(Client.objects.exists())
        self.assertEqual(ArchivedOrder.objects.count(), 2)
        self.assertFalse(Order.objects.exists())

    def test_delete_without_saving(self):
        self.closed_order("completed")
        self.client.post(reverse("clients:delete", args=[self.client_obj.pk]), {"mode": "discard"})
        self.assertFalse(Client.objects.exists())
        self.assertFalse(ArchivedOrder.objects.exists())
        self.assertFalse(OrderItem.objects.exists())

    def test_archiving_is_blocked_while_an_order_is_accepted(self):
        create_order(self.client_obj, [OrderItemData(self.service, 1)])
        url = reverse("clients:delete", args=[self.client_obj.pk])
        response = self.client.get(url)
        self.assertFalse(response.context["archive_allowed"])
        self.assertEqual(response.context["default_mode"], "discard")
        self.assertContains(response, "Недоступно")
        # a forged request still cannot archive: the database refuses and nothing is changed
        blocked = self.client.post(url, {"mode": "archive"})
        self.assertRedirects(blocked, url)
        self.assertTrue(Client.objects.exists())
        self.assertTrue(Order.objects.exists())

    def test_get_does_not_delete(self):
        self.client.get(reverse("clients:delete", args=[self.client_obj.pk]))
        self.assertTrue(Client.objects.exists())
