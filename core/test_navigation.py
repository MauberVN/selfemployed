"""The "back" links lead to the page that was open before (see core/navigation.py)."""

import re
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from catalog.models import Service
from clients.models import Client
from orders.services import OrderItemData, create_order

User = get_user_model()


def back_href(response):
    match = re.search(r'<a class="breadcrumb-back" href="([^"]*)">', response.content.decode())
    return match.group(1).replace("&amp;", "&") if match else None


class BackLinkTests(TestCase):
    def setUp(self):
        owner = User.objects.create_user("owner", password="river-stone-2026")
        self.client.force_login(owner)
        self.service = Service.objects.create(
            name="Logo", price=Decimal("100"), estimated_duration=timedelta(hours=1)
        )
        self.ivan = Client.objects.create(phone="+375291234567", name="Ivan")
        self.order = create_order(self.ivan, [OrderItemData(self.service, 1)])
        self.list_url = reverse("orders:index") + "?s=accepted&q=Ivan"
        self.order_url = reverse("orders:detail", args=[self.order.pk])
        self.client_url = reverse("clients:detail", args=[self.ivan.pk])

    def test_without_history_the_default_is_used(self):
        response = self.client.get(self.client_url)
        self.assertEqual(back_href(response), reverse("clients:list"))

    def test_the_client_opened_from_the_order_list_leads_back_to_the_filtered_list(self):
        self.client.get(self.list_url)
        response = self.client.get(self.client_url)
        self.assertEqual(back_href(response), self.list_url)

    def test_the_client_opened_through_an_order_leads_back_to_the_order_and_then_to_the_list(self):
        self.client.get(self.list_url)
        self.client.get(self.order_url)
        response = self.client.get(self.client_url)
        self.assertEqual(back_href(response), self.order_url)
        # going back cuts the history: the order page leads to the list again
        response = self.client.get(self.order_url)
        self.assertEqual(back_href(response), self.list_url)

    def test_the_wording_follows_the_target(self):
        self.client.get(self.list_url)
        self.client.get(self.order_url)
        html = self.client.get(self.client_url).content.decode()
        self.assertIn("К заказу", html.split("breadcrumb-back")[1][:200])
        html = self.client.get(self.order_url).content.decode()
        self.assertIn("К списку заказов", html.split("breadcrumb-back")[1][:200])

    def test_an_edit_form_exists_only_in_its_window(self):
        url = reverse("clients:edit", args=[self.ivan.pk])
        self.assertIsNone(back_href(self.client.get(url)))
        self.assertEqual(self.client.get(url, HTTP_SEC_FETCH_DEST="document").status_code, 404)

    def test_saving_a_new_order_does_not_leave_the_form_in_the_history(self):
        self.client.get(self.list_url)
        self.client.get(reverse("orders:create"))
        response = self.client.post(
            reverse("orders:create"),
            {
                "client": self.ivan.pk,
                "items-TOTAL_FORMS": 1,
                "items-INITIAL_FORMS": 0,
                "items-0-service": self.service.pk,
                "items-0-quantity": 1,
            },
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(back_href(response), self.list_url)

    def test_the_calendar_and_the_archive_are_remembered_too(self):
        self.client.get(reverse("orders:calendar"))
        response = self.client.get(self.order_url)
        self.assertEqual(back_href(response), reverse("orders:calendar"))

    def test_an_unknown_address_in_the_history_is_not_followed(self):
        session = self.client.session
        session["nav_stack"] = ["https://evil.example/", "/nowhere/"]
        session.save()
        response = self.client.get(self.client_url)
        self.assertEqual(back_href(response), reverse("clients:list"))

    def test_the_history_is_limited(self):
        for number in range(45):
            self.client.get(reverse("orders:index") + f"?q=n{number}")
        self.assertLessEqual(len(self.client.session["nav_stack"]), 30)
