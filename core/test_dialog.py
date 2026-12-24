from django.urls import reverse

from catalog.models import Service
from clients.models import Client
from django.contrib.auth import get_user_model
from django.test import TestCase
from preferences.models import Preferences

FRAME = {"HTTP_SEC_FETCH_DEST": "iframe"}


class AddWindowTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_user("owner", password="x-Long-pass-123"))

    def test_add_forms_have_no_page_of_their_own(self):
        for name in ("clients:create", "catalog:create", "orders:create"):
            with self.subTest(name=name):
                response = self.client.get(reverse(name), HTTP_SEC_FETCH_DEST="document")
                self.assertEqual(response.status_code, 404)
                framed = self.client.get(reverse(name), **FRAME)
                self.assertNotContains(framed, "app-navbar")

    def test_after_saving_the_frame_sends_the_page_to_the_result(self):
        response = self.client.post(reverse("clients:create"), {"phone_code": "375", "phone": "291234567"}, **FRAME)
        target = reverse("clients:detail", args=[Client.objects.get().pk])
        self.assertContains(response, f'data-go="{target}"')

    def test_lists_open_the_window(self):
        for name, kind in (("clients:list", "client"), ("catalog:list", "service"), ("orders:calendar", "order")):
            with self.subTest(name=name):
                self.assertContains(self.client.get(reverse(name)), f'data-create="{kind}"')
        self.assertFalse(Service.objects.exists())

    def test_the_chosen_theme_is_on_the_page(self):
        Preferences.objects.update_or_create(pk=1, defaults={})
        preferences = Preferences.objects.get(pk=1)
        preferences.theme = "dark"
        preferences.save()
        self.assertContains(self.client.get(reverse("clients:list")), 'data-bs-theme="dark"')
