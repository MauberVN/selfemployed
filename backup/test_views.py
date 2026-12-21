"""Tests of the backup page: export download, import form, access control."""

import io
import json
import re
import zlib
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from catalog.models import Service
from clients.models import Client
from orders import services
from orders.models import Order
from orders.services import OrderItemData

from . import codec

User = get_user_model()


class BackupPageTestCase(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("owner", password="river-stone-2026")
        self.client.force_login(self.owner)
        self.service = Service.objects.create(
            name="Сайт", price=Decimal("100.00"), estimated_duration=timedelta(hours=2)
        )
        self.person = Client.objects.create(phone="+375291234567", name="Иван")
        self.order = services.create_order(self.person, [OrderItemData(self.service, 1)])

    def export(self):
        return self.client.post(reverse("backup:export"))

    def upload(self, content, mode="replace", name="backup.sebak"):
        data = {
            "import-file": SimpleUploadedFile(name, content, content_type="application/octet-stream"),
            "import-mode": mode,
        }
        return self.client.post(reverse("backup:import"), data)


class AccessTests(BackupPageTestCase):
    def test_anonymous_user_is_sent_to_login(self):
        self.client.logout()
        for name in ("backup:index", "backup:export", "backup:import"):
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 302, name)
            self.assertIn("/login/", response["Location"])

    def test_anonymous_post_does_not_export_anything(self):
        self.client.logout()
        response = self.export()
        self.assertEqual(response.status_code, 302)
        self.assertNotEqual(response.get("Content-Type"), "application/zip")

    def test_anonymous_post_does_not_import_anything(self):
        raw = codec.build_backup()
        self.client.logout()
        response = self.upload(raw)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Client.objects.count(), 1)

    def test_export_and_import_accept_only_post(self):
        self.assertEqual(self.client.get(reverse("backup:export")).status_code, 405)
        self.assertEqual(self.client.get(reverse("backup:import")).status_code, 405)

    def test_page_accepts_only_get(self):
        self.assertEqual(self.client.post(reverse("backup:index")).status_code, 405)

    def test_csrf_is_enforced(self):
        from django.test import Client as HttpClient

        strict = HttpClient(enforce_csrf_checks=True)
        strict.force_login(self.owner)
        self.assertEqual(strict.post(reverse("backup:export"), {}).status_code, 403)
        self.assertEqual(strict.post(reverse("backup:import"), {}).status_code, 403)


class PageTests(BackupPageTestCase):
    def test_page_offers_both_modes_and_warns_about_replacing(self):
        page = self.client.get(reverse("backup:index"))
        self.assertContains(page, 'value="merge" checked')
        self.assertContains(page, 'value="replace"')
        self.assertContains(page, "Все текущие данные будут удалены")
        self.assertNotContains(page, "Пароль архива")

    def test_page_shows_both_forms_and_the_current_counts(self):
        response = self.client.get(reverse("backup:index"))
        self.assertContains(response, "Сохранить данные в файл")
        self.assertContains(response, "Восстановить данные из файла")
        self.assertContains(response, "клиентов — 1, услуг — 1, заказов — 1, архивных заказов — 0")
        self.assertContains(response, 'enctype="multipart/form-data"')
        self.assertContains(response, 'type="file"')


    def test_the_backup_is_a_section_of_the_settings_and_not_a_menu_item(self):
        self.assertEqual(reverse("backup:index"), "/settings/backup/")
        html = self.client.get(reverse("backup:index")).content.decode()
        self.assertIn('data-settings-window data-active="backup"', html)
        other = self.client.get(reverse("clients:list")).content.decode()
        self.assertNotIn("Резервная копия</a>", other)  # no link of its own in the navigation
        settings = self.client.get(reverse("preferences:index")).content.decode()
        self.assertIn('id="panel-backup"', settings)  # the section is in the settings window

    def test_pages_are_not_cached(self):
        response = self.client.get(reverse("backup:index"))
        self.assertIn("no-store", response["Cache-Control"])


class ExportTests(BackupPageTestCase):
    def test_download(self):
        response = self.export()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/octet-stream")
        self.assertRegex(
            response["Content-Disposition"],
            r'^attachment; filename="selfemployed-backup-\d{4}-\d{2}-\d{2}-\d{4}\.sebak"$',
        )
        self.assertIn("no-store", response["Cache-Control"])
        _manifest, data = codec.read_archive(response.content)
        self.assertEqual(data["clients"][0]["phone"], "+375291234567")


class ImportTests(BackupPageTestCase):
    def test_import_replaces_the_data_and_reports_counts(self):
        raw = codec.build_backup()
        Client.objects.create(phone="+375445556677", name="Лишний")
        response = self.upload(raw)
        self.assertRedirects(response, reverse("backup:index"), fetch_redirect_response=False)
        self.assertEqual(Client.objects.count(), 1)
        self.assertFalse(Client.objects.filter(name="Лишний").exists())
        page = self.client.get(reverse("backup:index"))
        self.assertContains(page, "Данные заменены. Клиентов: 1, услуг: 1, заказов: 1, архивных заказов: 0.")

    def test_login_survives_an_import(self):
        raw = codec.build_backup()
        self.upload(raw)
        self.assertEqual(self.client.get(reverse("backup:index")).status_code, 200)
        self.assertEqual(User.objects.count(), 1)

    def test_adding_is_the_default_and_keeps_the_current_data(self):
        raw = codec.build_backup()
        Client.objects.create(phone="+375445556677", name="Лишний")
        response = self.upload(raw, mode="")
        self.assertRedirects(response, reverse("backup:index"), fetch_redirect_response=False)
        self.assertTrue(Client.objects.filter(name="Лишний").exists())
        page = self.client.get(reverse("backup:index"))
        self.assertContains(page, "Данные добавлены. Клиентов: 0, услуг: 0, заказов: 0, архивных заказов: 0.")

    def test_file_is_required(self):
        response = self.client.post(reverse("backup:import"), {"import-mode": "replace"})
        self.assertContains(response, "Выберите файл резервной копии", status_code=400)

    def test_garbage_file_is_explained_and_data_stays(self):
        response = self.upload(b"definitely not a zip")
        self.assertContains(response, "не файл резервной копии", status_code=400)
        self.assertEqual(Client.objects.count(), 1)

    def test_database_rule_violation_is_explained_and_data_stays(self):
        def change(manifest, data):
            data["order_items"][0]["quantity"] = 0

        raw = codec.build_backup()
        manifest, data = codec.read_archive(raw)
        change(manifest, data)
        bad = codec._pack(manifest, data)
        response = self.upload(bad)
        self.assertContains(response, "order_items_quantity", status_code=400)
        self.assertContains(response, "не изменены", status_code=400)
        self.assertEqual(Order.objects.count(), 1)

    def test_oversized_file_is_rejected_before_reading(self):
        from unittest import mock

        raw = codec.build_backup()
        with mock.patch("backup.forms.MAX_ARCHIVE_BYTES", 10):
            response = self.upload(raw)
        self.assertContains(response, "слишком большой", status_code=400)

    def test_error_page_keeps_the_export_form_working(self):
        response = self.upload(b"garbage")
        html = response.content.decode()
        # logout + settings + password + phrase + export + import
        self.assertEqual(len(re.findall(r"<form ", html)), 6)
        self.assertIn('action="/settings/backup/export/"', html)
        self.assertIn('data-settings-window data-active="backup"', html)
