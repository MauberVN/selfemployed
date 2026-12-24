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
        self.assertContains(response, "Клиент с таким номером уже есть")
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
        self.assertContains(clash, "Клиент с таким номером уже есть")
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
        service = Service.objects.create(name="Логотип", price=Decimal("100"), estimated_duration=timedelta(hours=1))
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

    def test_nothing_found_message(self):
        response = self.client.get(reverse("clients:list"), {"q": "нет такого"})
        self.assertContains(response, "Никого не нашли")

    def test_empty_state(self):
        Order.objects.all().delete()
        Client.objects.all().delete()
        response = self.client.get(reverse("clients:list"))
        self.assertContains(response, "Клиентов пока нет")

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
        self.assertContains(response, "row-overdue")
        self.assertNotContains(response, "status-overdue")

    def test_client_without_orders(self):
        client = Client.objects.create(phone="+375291234567")
        response = self.client.get(reverse("clients:detail", args=[client.pk]))
        self.assertContains(response, "У этого клиента пока нет заказов")


class ClientDeleteTests(LoggedInTestCase):
    def setUp(self):
        super().setUp()
        self.client_obj = Client.objects.create(phone="+375291234567", name="Иван")
        self.service = Service.objects.create(name="Логотип", price=Decimal("150"), estimated_duration=timedelta(hours=1))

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

    def test_closed_orders_offer_the_archive_or_deletion(self):
        self.closed_order("completed")
        self.closed_order("canceled")
        url = reverse("clients:delete", args=[self.client_obj.pk])
        response = self.client.get(url)
        self.assertContains(response, "Вы уверены?")
        self.assertContains(response, 'value="archive">В архив</button>')
        self.assertContains(response, 'value="discard">Удалить</button>')
        self.assertNotContains(response, "незаверш")
        # "to the archive" is first in the page: Enter never deletes without saving
        html = response.content.decode()
        self.assertLess(html.index('value="archive"'), html.index('value="discard"'))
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

    def test_only_accepted_orders_give_no_choice(self):
        create_order(self.client_obj, [OrderItemData(self.service, 1)])
        url = reverse("clients:delete", args=[self.client_obj.pk])
        response = self.client.get(url)
        self.assertContains(response, "1 незавершённый заказ, он не попадёт в архив")
        self.assertNotContains(response, 'value="archive"')
        self.client.post(url, {"mode": "archive"})  # nothing to archive, even when forged
        self.assertFalse(Client.objects.exists())
        self.assertFalse(ArchivedOrder.objects.exists())

    def test_closed_orders_are_archived_beside_accepted_ones(self):
        for _ in range(2):
            create_order(self.client_obj, [OrderItemData(self.service, 1)])
        self.closed_order("completed")
        url = reverse("clients:delete", args=[self.client_obj.pk])
        response = self.client.get(url)
        self.assertContains(response, "2 незавершённых заказа, они не попадут в архив")
        self.assertContains(response, "Что делать с остальными?")
        self.client.post(url, {"mode": "archive"})
        self.assertFalse(Order.objects.exists())
        self.assertEqual(list(ArchivedOrder.objects.values_list("status", flat=True)), ["completed"])

    def test_explicit_choice_is_required_for_closed_orders(self):
        self.closed_order("completed")
        url = reverse("clients:delete", args=[self.client_obj.pk])
        for data in ({}, {"mode": "whatever"}):
            with self.subTest(data=data):
                self.assertEqual(self.client.post(url, data).status_code, 200)
                self.assertTrue(Client.objects.exists())
                self.assertTrue(Order.objects.exists())

    def test_the_back_link_replaces_the_cancel_button(self):
        self.closed_order("completed")
        html = self.client.get(reverse("clients:delete", args=[self.client_obj.pk])).content.decode()
        self.assertNotIn(">Отмена</a>", html)
        self.assertIn("breadcrumb-back", html)

    def test_get_does_not_delete(self):
        self.client.get(reverse("clients:delete", args=[self.client_obj.pk]))
        self.assertTrue(Client.objects.exists())


class ClientDeletePluralTests(LoggedInTestCase):
    def test_the_noun_agrees_with_the_number(self):
        from django.utils.translation import ngettext, override

        one = "У клиента есть %(n)s незавершённый заказ, он не попадёт в архив."
        many = "У клиента есть %(n)s незавершённых заказов, они не попадут в архив."
        with override("ru"):
            for n, ending in ((1, "заказ,"), (2, "заказа,"), (5, "заказов,"), (11, "заказов,"), (21, "заказ,"), (22, "заказа,")):
                with self.subTest(n=n):
                    self.assertIn(ending, ngettext(one, many, n) % {"n": n})
