from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from catalog.models import Service
from clients.models import Client

from .models import ArchivedOrder, Order
from .services import OrderItemData, change_status, create_order, delete_order

User = get_user_model()
NBSP = "\u00a0"


def items_data(rows, initial=0, prefix="items"):
    """POST data of the items formset. rows: dicts with service, quantity, unit_price, item_id, delete."""
    data = {
        f"{prefix}-TOTAL_FORMS": str(len(rows)),
        f"{prefix}-INITIAL_FORMS": str(initial),
        f"{prefix}-MIN_NUM_FORMS": "0",
        f"{prefix}-MAX_NUM_FORMS": "1000",
    }
    for i, row in enumerate(rows):
        data[f"{prefix}-{i}-service"] = str(row["service"])
        data[f"{prefix}-{i}-quantity"] = str(row.get("quantity", 1))
        data[f"{prefix}-{i}-unit_price"] = str(row.get("unit_price", ""))
        if row.get("item_id"):
            data[f"{prefix}-{i}-item_id"] = str(row["item_id"])
        if row.get("delete"):
            data[f"{prefix}-{i}-DELETE"] = "on"
    return data


class OrdersTestCase(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("owner", password="river-stone-2026")
        self.client.force_login(self.owner)
        self.ivan = Client.objects.create(phone="+375291234567", name="Иван")
        self.anna = Client.objects.create(phone="+375447654321", name="Анна")
        self.logo = Service.objects.create(name="Логотип", price=Decimal("150"), estimated_duration=timedelta(hours=2))
        self.site = Service.objects.create(name="Сайт", price=Decimal("1250"), estimated_duration=timedelta(days=3))
        self.free = Service.objects.create(name="Консультация", price=Decimal("20"), estimated_duration=timedelta(hours=1))

    def order(self, client=None, services=((None, 1),), **kwargs):
        services = [(s or self.logo, q) for s, q in services]
        return create_order(client or self.ivan, [OrderItemData(s, q) for s, q in services], **kwargs)


class OrderListTests(OrdersTestCase):
    def numbers(self, response):
        return [o.pk for o in response.context["page_obj"]]

    def test_empty_state_has_one_primary_button(self):
        html = self.client.get(reverse("orders:index")).content.decode()
        self.assertIn("Заказов пока нет", html)
        self.assertEqual(html.count("btn btn-primary"), 1)

    def test_list_shows_status_total_and_client(self):
        order = self.order(services=[(self.logo, 2)])
        response = self.client.get(reverse("orders:index"))
        self.assertContains(response, f'>{order.pk}</a>')  # the "№" is in the column header only
        self.assertContains(response, "Иван")
        self.assertContains(response, f"300,00{NBSP}Br")
        self.assertContains(response, "status-accepted")
        self.assertContains(response, 'role="region"')

    def test_new_orders_first_by_default(self):
        old = self.order(accepted_at=timezone.now() - timedelta(days=5))
        new = self.order()
        self.assertEqual(self.numbers(self.client.get(reverse("orders:index"))), [new.pk, old.pk])

    def test_deadline_sort_puts_accepted_orders_first_by_planned_date(self):
        late = self.order(services=[(self.site, 1)])
        soon = self.order(services=[(self.logo, 1)])
        done = self.order()
        change_status(done.pk, "completed")
        response = self.client.get(reverse("orders:index"), {"sort": "planned"})
        self.assertEqual(self.numbers(response), [soon.pk, late.pk, done.pk])

    def test_status_filters(self):
        accepted = self.order()
        overdue = self.order(accepted_at=timezone.now() - timedelta(days=2))
        done = self.order()
        change_status(done.pk, "completed")
        gone = self.order()
        change_status(gone.pk, "canceled")
        url = reverse("orders:index")
        self.assertEqual(set(self.numbers(self.client.get(url, {"s": "accepted"}))), {accepted.pk, overdue.pk})
        self.assertEqual(self.numbers(self.client.get(url, {"s": "overdue"})), [overdue.pk])
        self.assertEqual(self.numbers(self.client.get(url, {"s": "completed"})), [done.pk])
        self.assertEqual(self.numbers(self.client.get(url, {"s": "canceled"})), [gone.pk])
        self.assertContains(self.client.get(url, {"s": "overdue"}), "row-overdue")

    def test_zero_duration_order_is_overdue_only_after_its_day(self):
        # no deadline: the planned date was set by hand to the accepted date
        now = timezone.now()
        past = now - timedelta(days=1, hours=1)
        today = self.order(services=[(self.free, 1)], accepted_at=now, planned_at=now)
        yesterday = self.order(services=[(self.free, 1)], accepted_at=past, planned_at=past)
        response = self.client.get(reverse("orders:index"), {"s": "overdue"})
        self.assertEqual(self.numbers(response), [yesterday.pk])
        self.assertNotIn(today.pk, self.numbers(response))
        html = self.client.get(reverse("orders:index")).content.decode()
        # no "no deadline" note: such an order is due at 23:59 of the day it was accepted
        self.assertNotIn("без срока", html)
        self.assertIn("23:59", html)

    def test_search(self):
        a = self.order(self.ivan, [(self.logo, 1)])
        b = self.order(self.anna, [(self.site, 1)])
        url = reverse("orders:index")
        self.assertEqual(self.numbers(self.client.get(url, {"q": "анн"})), [b.pk])
        self.assertEqual(self.numbers(self.client.get(url, {"q": "29 123"})), [a.pk])
        self.assertEqual(self.numbers(self.client.get(url, {"q": "сайт"})), [b.pk])
        self.assertEqual(self.numbers(self.client.get(url, {"q": f"№{a.pk}"})), [a.pk])
        Order.objects.filter(pk=a.pk).update(description="срочный заказ")
        self.assertEqual(self.numbers(self.client.get(url, {"q": "срочный"})), [a.pk])
        self.assertContains(self.client.get(url, {"q": "нет такого"}), "Заказов не нашли")

    def test_pagination_keeps_the_filter(self):
        for _ in range(27):
            self.order()
        response = self.client.get(reverse("orders:index"), {"s": "accepted"})
        self.assertContains(response, "Страница 1 из 2")
        self.assertContains(response, "?s=accepted&amp;page=2")

    def test_archive_link_shows_the_count(self):
        order = self.order()
        change_status(order.pk, "completed")
        delete_order(Order.objects.get(pk=order.pk), archive=True)
        self.assertContains(self.client.get(reverse("orders:index")), "Архив (1)")


class OrderDetailTests(OrdersTestCase):
    def test_detail_shows_everything(self):
        order = self.order(services=[(self.logo, 2), (self.site, 1)], description="Фирменный стиль")
        response = self.client.get(reverse("orders:detail", args=[order.pk]))
        self.assertContains(response, f"Заказ №{order.pk}")
        self.assertContains(response, "Фирменный стиль")
        self.assertContains(response, f"1{NBSP}550,00{NBSP}Br")  # 2*150 + 1250
        self.assertContains(response, reverse("clients:detail", args=[self.ivan.pk]))
        self.assertContains(response, "Завершить заказ")
        self.assertNotContains(response, "Вернуть в работу")

    def test_the_actions_look_alike_and_delete_is_separate(self):
        order = self.order()
        html = self.client.get(reverse("orders:detail", args=[order.pk])).content.decode()
        main = html.split("<main")[1].split("</main>")[0]  # not the windows of the page frame
        self.assertEqual(main.count("btn btn-primary"), 0)
        self.assertEqual(main.count("btn btn-outline-primary"), 3)  # complete, cancel, edit; delete is the danger button
        self.assertIn("btn btn-danger", main)
        self.assertNotIn("Другие действия", html)  # the delete button stands alone, no heading, no rule
        self.assertNotIn("<hr", html)

    def test_buttons_depend_on_the_status(self):
        order = self.order()
        change_status(order.pk, "completed")
        html = self.client.get(reverse("orders:detail", args=[order.pk])).content.decode()
        self.assertIn("Вернуть в работу", html)
        self.assertIn("Отменить заказ", html)
        self.assertNotIn("Завершить заказ", html)
        self.assertNotIn("btn btn-primary", html)
        self.assertIn("Дата завершения", html)

    def test_overdue_note(self):
        order = self.order(accepted_at=timezone.now() - timedelta(days=3))
        response = self.client.get(reverse("orders:detail", args=[order.pk]))
        self.assertNotContains(response, "status-overdue")  # the pill does not change
        self.assertContains(response, "срок прошёл")

    def test_missing_order_is_404(self):
        self.assertEqual(self.client.get(reverse("orders:detail", args=[999])).status_code, 404)


class OrderStatusTests(OrdersTestCase):
    def test_status_buttons(self):
        order = self.order()
        url = reverse("orders:status", args=[order.pk])
        response = self.client.post(url, {"status": "completed"})
        self.assertRedirects(response, reverse("orders:detail", args=[order.pk]))
        order.refresh_from_db()
        self.assertEqual(order.status, "completed")
        self.assertIsNotNone(order.completed_at)
        self.client.post(url, {"status": "canceled"})
        order.refresh_from_db()
        self.assertEqual((order.status, order.completed_at is None), ("canceled", True))
        self.client.post(url, {"status": "accepted"})
        order.refresh_from_db()
        self.assertEqual((order.status, order.canceled_at), ("accepted", None))

    def test_messages_name_the_action(self):
        order = self.order()
        response = self.client.post(reverse("orders:status", args=[order.pk]), {"status": "completed"}, follow=True)
        self.assertContains(response, f"Заказ №{order.pk} завершён")

    def test_requires_post_and_a_known_status(self):
        order = self.order()
        url = reverse("orders:status", args=[order.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.post(url, {"status": "nonsense"})
        order.refresh_from_db()
        self.assertEqual(order.status, "accepted")

    def test_missing_order(self):
        response = self.client.post(reverse("orders:status", args=[999]), {"status": "completed"})
        self.assertRedirects(response, reverse("orders:index"))


class OrderCreateTests(OrdersTestCase):
    url = property(lambda self: reverse("orders:create"))

    def post(self, rows, **fields):
        data = {"client": str(self.ivan.pk), "description": "", **fields}
        data.update(items_data(rows))
        return self.client.post(self.url, data)

    def test_form_page(self):
        html = self.client.get(self.url).content.decode()
        self.assertIn("Новый заказ", html)
        self.assertIn('data-price="150.00"', html)  # the price travels with the option
        self.assertIn('id="item-template"', html)
        self.assertIn("js/order-form.js", html)
        self.assertEqual(html.split("<dialog")[0].count("btn btn-primary"), 1)  # the date window has its own

    def test_client_can_be_preselected_from_the_client_page(self):
        response = self.client.get(self.url, {"client": self.anna.pk})
        self.assertEqual(response.context["form"]["client"].value(), str(self.anna.pk))

    def test_create_with_existing_client(self):
        response = self.post([{"service": self.logo.pk, "quantity": 2}, {"service": self.site.pk, "quantity": 1}], description="Стиль")
        order = Order.objects.get()
        self.assertRedirects(response, reverse("orders:detail", args=[order.pk]))
        self.assertEqual((order.client, order.description), (self.ivan, "Стиль"))
        self.assertEqual(order.planned_at - order.accepted_at, timedelta(days=3, hours=4))
        prices = {i.service.name: i.unit_price for i in order.items.select_related("service")}
        self.assertEqual(prices, {"Логотип": Decimal("150.00"), "Сайт": Decimal("1250.00")})

    def test_price_can_be_typed_with_a_comma(self):
        self.post([{"service": self.logo.pk, "quantity": 1, "unit_price": "99,50"}])
        self.assertEqual(Order.objects.get().items.get().unit_price, Decimal("99.50"))

    def test_changing_the_service_price_later_does_not_touch_the_order(self):
        self.post([{"service": self.logo.pk, "quantity": 1}])
        self.logo.price = Decimal("999")
        self.logo.save()
        self.assertEqual(Order.objects.get().items.get().unit_price, Decimal("150.00"))

    def test_create_with_a_new_client(self):
        response = self.client.post(
            self.url,
            {"client": "", "new_phone": "8 029 555-66-77", "new_name": "  Пётр  ", **items_data([{"service": self.logo.pk}])},
        )
        order = Order.objects.get()
        self.assertRedirects(response, reverse("orders:detail", args=[order.pk]))
        self.assertEqual((order.client.phone, order.client.name), ("+375295556677", "Пётр"))

    def test_new_client_needs_a_phone(self):
        response = self.client.post(self.url, {"client": "", **items_data([{"service": self.logo.pk}])})
        self.assertContains(response, "Выберите клиента в списке или укажите телефон нового клиента")
        self.assertFalse(Order.objects.exists())

    def test_duplicate_phone_offers_the_existing_client(self):
        data = {"client": "", "new_phone": "+375 29 123-45-67", "new_name": "Другой", **items_data([{"service": self.logo.pk}])}
        response = self.client.post(self.url, data)
        self.assertContains(response, "Клиент с таким номером уже есть")
        self.assertContains(response, f'name="use_client" value="{self.ivan.pk}"')
        self.assertContains(response, "Использовать клиента «Иван» и сохранить заказ")
        self.assertFalse(Order.objects.exists())
        self.assertEqual(Client.objects.count(), 2)
        # the button substitutes the existing client and saves the order
        data["use_client"] = str(self.ivan.pk)
        response = self.client.post(self.url, data)
        order = Order.objects.get()
        self.assertRedirects(response, reverse("orders:detail", args=[order.pk]))
        self.assertEqual(order.client, self.ivan)
        self.assertEqual(Client.objects.count(), 2)

    def test_a_new_client_is_not_created_when_the_order_is_invalid(self):
        response = self.client.post(
            self.url,
            {"client": "", "new_phone": "+375 29 555-66-77", **items_data([{"service": self.logo.pk, "quantity": 0}])},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Client.objects.count(), 2)

    def test_an_order_needs_a_line(self):
        data = {"client": str(self.ivan.pk), **items_data([])}
        response = self.client.post(self.url, data)
        self.assertContains(response, "Добавьте в заказ хотя бы одну услугу")
        self.assertContains(response, 'role="alert"')
        self.assertFalse(Order.objects.exists())

    def test_an_empty_extra_line_turns_red_and_nothing_is_saved(self):
        rows = [{"service": self.logo.pk, "quantity": 1}]
        data = {"client": str(self.ivan.pk), **items_data(rows)}
        data["items-TOTAL_FORMS"] = "2"  # a second, untouched line
        data["items-1-service"] = data["items-1-quantity"] = data["items-1-unit_price"] = ""
        response = self.client.post(self.url, data)
        self.assertFalse(Order.objects.exists())
        self.assertContains(response, 'id="id_items-1-service_error"')
        self.assertContains(response, 'id="id_items-1-quantity_error"')

    def test_a_line_removed_by_the_page_leaves_a_gap_in_the_indexes(self):
        data = {"client": str(self.ivan.pk), **items_data([{"service": self.logo.pk}])}
        data["items-TOTAL_FORMS"] = "3"  # lines 1 was removed in the browser, line 2 was added
        data["items-2-service"] = str(self.site.pk)
        data["items-2-quantity"] = "1"
        data["items-2-unit_price"] = ""
        self.client.post(self.url, data)
        self.assertEqual(sorted(Order.objects.get().items.values_list("service__name", flat=True)), ["Логотип", "Сайт"])

    def test_validation_messages_are_in_russian(self):
        response = self.post([{"service": self.logo.pk, "quantity": 0}, {"service": self.logo.pk, "quantity": 1, "unit_price": "-5"}])
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Order.objects.exists())
        response = self.post([{"service": self.logo.pk}, {"service": self.logo.pk}])
        self.assertContains(response, "Одна услуга указана в заказе несколько раз")

    def test_inactive_services_are_not_offered_and_not_accepted(self):
        self.free.is_active = False
        self.free.save()
        self.assertNotContains(self.client.get(self.url), "Консультация")
        response = self.post([{"service": self.free.pk}])
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Order.objects.exists())

    def test_dates_can_be_given_by_hand(self):
        accepted = (timezone.localtime() - timedelta(days=2)).replace(second=0, microsecond=0)
        planned = accepted + timedelta(days=10)
        self.post(
            [{"service": self.logo.pk}],
            accepted_at=accepted.strftime("%Y-%m-%dT%H:%M"),
            planned_at=planned.strftime("%Y-%m-%dT%H:%M"),
        )
        order = Order.objects.get()
        self.assertEqual(timezone.localtime(order.accepted_at).replace(second=0, microsecond=0), accepted)
        self.assertEqual(timezone.localtime(order.planned_at).replace(second=0, microsecond=0), planned)

    def test_contradicting_dates_are_explained(self):
        now = timezone.localtime()
        response = self.post(
            [{"service": self.logo.pk}],
            accepted_at=now.strftime("%Y-%m-%dT%H:%M"),
            planned_at=(now - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"),
        )
        self.assertContains(response, "Даты заказа противоречат друг другу")
        self.assertFalse(Order.objects.exists())
        self.assertContains(response, "<details class=\"mb-3\">")  # the dates stay collapsed: the error is general


class OrderEditTests(OrdersTestCase):
    def setUp(self):
        super().setUp()
        self.order_obj = self.order(services=[(self.logo, 2)], description="Старое")
        self.item = self.order_obj.items.get()
        self.url = reverse("orders:edit", args=[self.order_obj.pk])

    def post(self, rows, initial=1, **fields):
        data = {"client": str(self.ivan.pk), "description": "Старое", **fields}
        data.update(items_data(rows, initial=initial))
        return self.client.post(self.url, data)

    def keep(self, **extra):
        return {"service": self.logo.pk, "quantity": 2, "unit_price": "150,00", "item_id": self.item.pk, **extra}

    def test_form_shows_saved_lines_as_editable_rows_with_a_remove_button(self):
        html = self.client.get(self.url).content.decode()
        self.assertIn("Заказ №", html)
        self.assertIn(">Сохранить</button>", html)
        self.assertNotIn("Удалить позицию", html)  # no checkbox: the "Убрать" button of every row
        self.assertNotIn('type="checkbox"', html)
        self.assertIn("data-remove-row", html)
        self.assertRegex(html, r'<option value="\d+"[^>]*selected[^>]*>Логотип</option>')  # a saved line has a service select
        self.assertIn('name="new_phone"', html)  # a new client can be typed in here too
        self.assertIn("Старое", html)


    def test_a_new_client_can_be_created_while_editing(self):
        response = self.post([self.keep()], client="", new_code="375", new_phone="33 111-22-33", new_name="Пётр")
        self.assertRedirects(response, reverse("orders:detail", args=[self.order_obj.pk]))
        self.order_obj.refresh_from_db()
        self.assertEqual((self.order_obj.client.name, self.order_obj.client.phone), ("Пётр", "+375331112233"))

    def test_edit_line_client_and_description(self):
        response = self.post([self.keep(quantity=5, unit_price="100")], client=str(self.anna.pk), description="Новое")
        self.assertRedirects(response, reverse("orders:detail", args=[self.order_obj.pk]))
        self.order_obj.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual((self.order_obj.client, self.order_obj.description), (self.anna, "Новое"))
        self.assertEqual((self.item.quantity, self.item.unit_price), (5, Decimal("100.00")))
        self.assertEqual(self.order_obj.planned_at - self.order_obj.accepted_at, timedelta(hours=10))

    def test_saving_without_changes_keeps_the_dates(self):
        before = Order.objects.get(pk=self.order_obj.pk)
        initial_data = self.client.get(self.url).context
        form = initial_data["form"]
        self.post(
            [self.keep()],
            accepted_at=form["accepted_at"].value().strftime("%Y-%m-%dT%H:%M") if hasattr(form["accepted_at"].value(), "strftime") else form["accepted_at"].value(),
            planned_at=timezone.localtime(before.planned_at).strftime("%Y-%m-%dT%H:%M"),
        )
        after = Order.objects.get(pk=self.order_obj.pk)
        self.assertEqual((after.accepted_at, after.planned_at), (before.accepted_at, before.planned_at))

    def test_add_and_delete_lines(self):
        rows = [self.keep(delete=True), {"service": self.site.pk, "quantity": 1}]
        self.post(rows)
        names = list(self.order_obj.items.values_list("service__name", flat=True))
        self.assertEqual(names, ["Сайт"])

    def test_cannot_delete_every_line(self):
        response = self.post([self.keep(delete=True)])
        self.assertContains(response, "Добавьте в заказ хотя бы одну услугу")
        self.assertEqual(self.order_obj.items.count(), 1)

    def test_the_service_of_a_saved_line_can_be_changed(self):
        response = self.post([{**self.keep(), "service": self.site.pk, "unit_price": ""}])
        self.assertRedirects(response, reverse("orders:detail", args=[self.order_obj.pk]))
        line = self.order_obj.items.get()
        self.assertEqual((line.service, line.quantity, line.unit_price), (self.site, 2, self.site.price))

    def test_an_inactive_service_cannot_be_chosen_for_a_saved_line(self):
        self.site.is_active = False
        self.site.save()
        response = self.post([{**self.keep(), "service": self.site.pk}])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.order_obj.items.get().service, self.logo)

    def test_the_edit_page_starts_without_an_empty_new_line(self):
        response = self.client.get(self.url)
        self.assertEqual(len(response.context["formset"].forms), 1)  # only the saved line
        self.assertContains(response, 'name="items-TOTAL_FORMS" value="1"')

    def test_every_line_can_be_removed_but_the_order_cannot_be_saved_empty(self):
        response = self.post([{**self.keep(), "delete": True}])
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Добавьте в заказ хотя бы одну услугу")
        self.assertEqual(self.order_obj.items.count(), 1)

    def test_a_removed_line_is_deleted_even_if_its_fields_are_not_valid(self):
        other = {"service": self.site.pk, "quantity": 1}
        data = items_data([self.keep(delete=True, quantity="abc"), other], initial=1)
        data.update({"client": str(self.ivan.pk), "description": ""})
        self.assertRedirects(self.client.post(self.url, data), reverse("orders:detail", args=[self.order_obj.pk]))
        self.assertEqual([i.service for i in self.order_obj.items.all()], [self.site])

    def test_an_inactive_service_stays_in_its_line(self):
        self.logo.is_active = False
        self.logo.save()
        html = self.client.get(self.url).content.decode()
        self.assertRegex(html, r'<option value="\d+"[^>]*selected[^>]*>Логотип</option>')
        response = self.post([self.keep(quantity=3)])
        self.assertRedirects(response, reverse("orders:detail", args=[self.order_obj.pk]))

    def test_completed_order_shows_and_edits_its_completion_date(self):
        change_status(self.order_obj.pk, "completed")
        html = self.client.get(self.url).content.decode()
        self.assertIn('name="completed_at"', html)
        self.assertNotIn('name="canceled_at"', html)

    def test_missing_order_is_404(self):
        self.assertEqual(self.client.get(reverse("orders:edit", args=[999])).status_code, 404)


class OrderDeleteTests(OrdersTestCase):
    def test_accepted_order_can_only_be_deleted_for_good(self):
        order = self.order()
        url = reverse("orders:delete", args=[order.pk])
        html = self.client.get(url).content.decode()
        self.assertIn("сохранять в статистике пока нечего", html)
        self.assertNotIn('name="mode"', html)
        self.assertIn("alert alert-danger", html)
        self.assertRedirects(self.client.post(url), reverse("orders:index"))
        self.assertFalse(Order.objects.exists())
        self.assertFalse(ArchivedOrder.objects.exists())

    def test_closed_order_archive_is_the_default(self):
        order = self.order(services=[(self.logo, 2)])
        change_status(order.pk, "completed")
        url = reverse("orders:delete", args=[order.pk])
        response = self.client.get(url)
        self.assertEqual(response.context["default_mode"], "archive")
        self.assertContains(response, 'value="archive"\n                 checked')
        self.client.post(url, {"mode": "archive"}, follow=True)
        archived = ArchivedOrder.objects.get()
        self.assertEqual(archived.status, "completed")
        self.assertEqual(list(archived.items.values_list("service_name", "quantity")), [("Логотип", 2)])
        self.assertFalse(Order.objects.exists())

    def test_closed_order_can_be_deleted_without_saving(self):
        order = self.order()
        change_status(order.pk, "canceled")
        self.client.post(reverse("orders:delete", args=[order.pk]), {"mode": "discard"})
        self.assertFalse(Order.objects.exists())
        self.assertFalse(ArchivedOrder.objects.exists())

    def test_an_explicit_choice_is_required_for_a_closed_order(self):
        order = self.order()
        change_status(order.pk, "completed")
        response = self.client.post(reverse("orders:delete", args=[order.pk]), {})
        self.assertContains(response, "Выберите, что сделать с заказом")
        self.assertTrue(Order.objects.exists())

    def test_get_does_not_delete_and_cancel_comes_first(self):
        order = self.order()
        html = self.client.get(reverse("orders:delete", args=[order.pk])).content.decode()
        self.assertTrue(Order.objects.exists())
        self.assertIn(">Удалить</button>", html)
        self.assertNotIn(">Отмена</a>", html)

    def test_messages(self):
        order = self.order()
        change_status(order.pk, "completed")
        response = self.client.post(reverse("orders:delete", args=[order.pk]), {"mode": "archive"}, follow=True)
        self.assertContains(response, f"Заказ №{order.pk} удалён и сохранён в статистике")


class ArchiveTests(OrdersTestCase):
    def archive(self, services, status="completed"):
        order = self.order(services=services)
        change_status(order.pk, status)
        return delete_order(Order.objects.get(pk=order.pk), archive=True)

    def test_empty_archive(self):
        self.assertContains(self.client.get(reverse("orders:archive")), "Архив пуст")

    def test_list_has_no_personal_data(self):
        record = self.archive([(self.logo, 2), (self.site, 1)])
        response = self.client.get(reverse("orders:archive"))
        self.assertContains(response, f"№{record.pk}")
        self.assertContains(response, "Логотип × 2")
        self.assertContains(response, f"1{NBSP}550,00{NBSP}Br")
        self.assertNotContains(response, "Иван")
        self.assertNotContains(response, "+375")

    def test_search_and_filter(self):
        done = self.archive([(self.logo, 1)])
        gone = self.archive([(self.site, 1)], status="canceled")
        url = reverse("orders:archive")
        records = lambda response: [r.pk for r in response.context["page_obj"]]
        self.assertEqual(records(self.client.get(url, {"q": "сайт"})), [gone.pk])
        self.assertEqual(records(self.client.get(url, {"s": "completed"})), [done.pk])
        self.assertEqual(records(self.client.get(url, {"s": "canceled"})), [gone.pk])
        self.assertContains(self.client.get(url, {"q": "нет"}), "Записей не нашли")

    def test_delete_a_record(self):
        record = self.archive([(self.logo, 1)])
        url = reverse("orders:archive_delete", args=[record.pk])
        html = self.client.get(url).content.decode()
        self.assertIn("исчезнет из статистики", html)
        self.assertTrue(ArchivedOrder.objects.exists())
        self.assertRedirects(self.client.post(url), reverse("orders:archive"))
        self.assertFalse(ArchivedOrder.objects.exists())

    def test_records_cannot_be_edited(self):
        record = self.archive([(self.logo, 1)])
        self.assertEqual(self.client.get(f"/orders/archive/{record.pk}/edit/").status_code, 404)


class OrderPagesAccessTests(OrdersTestCase):
    def test_every_page_needs_login(self):
        order = self.order()
        self.client.logout()
        for name, args in [
            ("orders:index", []), ("orders:create", []), ("orders:archive", []),
            ("orders:detail", [order.pk]), ("orders:edit", [order.pk]), ("orders:delete", [order.pk]),
        ]:
            with self.subTest(page=name):
                response = self.client.get(reverse(name, args=args))
                self.assertEqual(response.status_code, 302)
                self.assertIn(reverse("accounts:login"), response["Location"])


class ClientPageLinksTests(OrdersTestCase):
    def test_client_card_links_to_orders_and_offers_a_new_one(self):
        order = self.order()
        html = self.client.get(reverse("clients:detail", args=[self.ivan.pk])).content.decode()
        self.assertIn(reverse("orders:detail", args=[order.pk]), html)
        self.assertIn(f"{reverse('orders:create')}?client={self.ivan.pk}", html)
        self.assertEqual(html.count("btn btn-primary"), 1)
        self.assertIn("Дата приёма", html)


class VocabularyTests(OrdersTestCase):
    def test_status_names_are_used_verbatim(self):
        order = self.order()
        change_status(order.pk, "completed")
        self.order()
        clients = self.client.get(reverse("clients:list")).content.decode()
        self.assertIn(">Незавершённых<span", clients)
        self.assertNotIn("Принято", clients)
        delete = self.client.get(reverse("clients:delete", args=[self.ivan.pk])).content.decode()
        self.assertIn("Принят: 1. Завершён: 1. Отменён: 0.", delete)


class InterfaceRequirementsTests(OrdersTestCase):
    """The requests about the look of the orders pages."""

    def test_the_list_columns_and_the_sort_choices(self):
        order = self.order()
        html = self.client.get(reverse("orders:index")).content.decode()
        self.assertNotIn(f"№{order.pk}", html.split("<tbody>")[1])  # no "№" sign in the cells
        for link in ("sort=-id", "sort=accepted", "sort=planned", "sort=-total"):
            self.assertIn(f'href="?{link}"', html)
        self.assertIn('name="s" value="overdue"', html)
        self.assertNotIn('id="sort"', html)
        self.assertNotIn("Новые сверху", html)

    def test_an_overdue_order_keeps_its_status_and_gets_a_colour(self):
        past = timezone.now() - timedelta(days=5)
        order = self.order(accepted_at=past)
        self.assertEqual(Order.objects.get(pk=order.pk).status, "accepted")
        html = self.client.get(reverse("orders:index")).content.decode()
        row = html.split("<tbody>")[1].split("</tr>")[0]
        self.assertIn('class="row-overdue"', row)
        self.assertNotIn("status-overdue", row)  # the pill looks like any accepted one: only the row is tinted
        self.assertIn("status-accepted", row)
        self.assertIn("Принят", row)
        self.assertNotIn("Просрочен<", row)
        self.order(accepted_at=timezone.now())
        html = self.client.get(reverse("orders:index")).content.decode()
        self.assertEqual(html.count('class="row-overdue"'), 1)  # the fresh order is not tinted

    def test_the_detail_header_has_the_number_and_the_status_on_one_line(self):
        order = self.order()
        html = self.client.get(reverse("orders:detail", args=[order.pk])).content.decode()
        header = html.split('class="page-header"')[1].split("</div>\n  </div>")[0]
        self.assertRegex(header, r'align-items-center[^>]*>\s*<h1[^>]*>Заказ №\d+</h1>\s*<span class="status')

    def test_the_edit_form_has_no_hints_and_no_optional_marks(self):
        order = self.order()
        html = self.client.get(reverse("orders:edit", args=[order.pk])).content.decode()
        for gone in (
            "(необязательно)",
            "Что нужно сделать, пожелания клиента.",
            "Цена копируется из услуги",
            "Пусто: текущий момент.",
            "Пусто: дата приёма плюс",
        ):
            self.assertNotIn(gone, html)
        self.assertRegex(html, r'<label class="form-label visually-hidden" for="id_client">')  # the heading names it

    def test_the_date_fields_open_the_styled_window_and_the_quantity_has_no_arrows(self):
        order = self.order()
        html = self.client.get(reverse("orders:edit", args=[order.pk])).content.decode()
        self.assertEqual(html.count("data-datetime"), 2)  # accepted and planned
        self.assertIn('id="datetime-dialog"', html)
        self.assertIn("js/datetime-picker.js", html)
        self.assertNotIn('type="datetime-local"', html)  # not the plain browser picker
        self.assertRegex(html, r'name="items-0-quantity"[^>]*class="[^"]*no-spin')
        self.assertRegex(html, r'value="\d\d\.\d\d\.\d{4} \d\d:\d\d"')

    def test_dates_typed_or_chosen_in_the_window_are_read(self):
        order = self.order()
        data = items_data([{"service": self.logo.pk, "quantity": 1, "item_id": order.items.get().pk}], initial=1)
        data.update({"client": str(self.ivan.pk), "accepted_at": "05.03.2026 14:30", "planned_at": "07.03.2026 09:00"})
        response = self.client.post(reverse("orders:edit", args=[order.pk]), data)
        self.assertRedirects(response, reverse("orders:detail", args=[order.pk]))
        order.refresh_from_db()
        local = timezone.localtime(order.accepted_at)
        self.assertEqual((local.day, local.month, local.hour, local.minute), (5, 3, 14, 30))
