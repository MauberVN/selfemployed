"""Tests of the backup page: export download, import form, access control."""

import io
import json
import re
import zipfile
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

    def export(self, password="", confirm=None):
        return self.client.post(
            reverse("backup:export"),
            {
                "export-password": password,
                "export-password_confirm": password if confirm is None else confirm,
            },
        )

    def upload(self, content, password="", confirm=True, name="backup.zip"):
        data = {
            "import-file": SimpleUploadedFile(name, content, content_type="application/zip"),
            "import-password": password,
        }
        if confirm:
            data["import-confirm"] = "on"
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
    def test_page_shows_both_forms_and_the_current_counts(self):
        response = self.client.get(reverse("backup:index"))
        self.assertContains(response, "Сохранить данные в файл")
        self.assertContains(response, "Восстановить данные из файла")
        self.assertContains(response, "клиентов — 1, услуг — 1, заказов — 1, архивных заказов — 0")
        self.assertContains(response, 'enctype="multipart/form-data"')
        self.assertContains(response, 'type="file"')

    def test_page_warns_about_replacing_data_and_about_passwords(self):
        html = self.client.get(reverse("backup:index")).content.decode()
        self.assertIn("будут удалены и заменены", html)
        self.assertIn("Забытый пароль восстановить нельзя", html)

    def test_password_fields_are_never_prefilled(self):
        response = self.export("a-long-password", confirm="different-one")
        self.assertNotContains(response, "a-long-password", status_code=400)
        self.assertNotContains(response, "different-one", status_code=400)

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
    def test_download_without_a_password(self):
        response = self.export()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/zip")
        disposition = response["Content-Disposition"]
        self.assertRegex(disposition, r'^attachment; filename="selfemployed-backup-\d{4}-\d{2}-\d{2}-\d{4}\.zip"$')
        self.assertIn("no-store", response["Cache-Control"])
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            data = json.loads(archive.read(codec.DATA_NAME))
        self.assertEqual(data["clients"][0]["phone"], "+375291234567")

    def test_download_with_a_password_is_encrypted(self):
        response = self.export("a-long-password")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("+375291234567".encode(), response.content)
        with self.assertRaises(codec.BackupPasswordError):
            codec.read_archive(response.content)
        codec.read_archive(response.content, "a-long-password")

    def test_passwords_must_match(self):
        response = self.export("a-long-password", confirm="a-long-passwore")
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "Пароли не совпадают", status_code=400)
        self.assertNotEqual(response.get("Content-Type"), "application/zip")

    def test_short_password_is_rejected(self):
        response = self.export("short")
        self.assertContains(response, "не короче 8 символов", status_code=400)

    def test_confirmation_without_a_password_is_rejected(self):
        response = self.export("", confirm="something")
        self.assertContains(response, "Пароли не совпадают", status_code=400)

    def test_password_with_spaces_is_not_trimmed(self):
        response = self.export("  spaced out  ")
        codec.read_archive(response.content, "  spaced out  ")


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

    def test_confirmation_is_required(self):
        raw = codec.build_backup()
        Client.objects.create(phone="+375445556677", name="Лишний")
        response = self.upload(raw, confirm=False)
        self.assertContains(response, "Подтвердите замену данных", status_code=400)
        self.assertTrue(Client.objects.filter(name="Лишний").exists())

    def test_file_is_required(self):
        response = self.client.post(reverse("backup:import"), {"import-confirm": "on"})
        self.assertContains(response, "Выберите файл резервной копии", status_code=400)

    def test_garbage_file_is_explained_and_data_stays(self):
        response = self.upload(b"definitely not a zip")
        self.assertContains(response, "не архив резервной копии", status_code=400)
        self.assertEqual(Client.objects.count(), 1)

    def test_encrypted_archive_asks_for_the_password(self):
        raw = codec.build_backup("a-long-password")
        response = self.upload(raw)
        self.assertContains(response, "Архив зашифрован: введите пароль", status_code=400)
        self.assertContains(response, 'id="id_import-password_error"', status_code=400)

    def test_wrong_password_is_shown_at_the_password_field(self):
        raw = codec.build_backup("a-long-password")
        Client.objects.create(phone="+375445556677", name="Лишний")
        response = self.upload(raw, password="wrong-password")
        self.assertContains(response, "Неверный пароль", status_code=400)
        self.assertTrue(Client.objects.filter(name="Лишний").exists())

    def test_right_password_restores(self):
        raw = codec.build_backup("a-long-password")
        Client.objects.create(phone="+375445556677", name="Лишний")
        self.upload(raw, password="a-long-password")
        self.assertFalse(Client.objects.filter(name="Лишний").exists())

    def test_database_rule_violation_is_explained_and_data_stays(self):
        def change(manifest, data):
            data["order_items"][0]["quantity"] = 0

        raw = codec.build_backup()
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            manifest = json.loads(archive.read(codec.MANIFEST_NAME))
            data = json.loads(archive.read(codec.DATA_NAME))
        change(manifest, data)
        bad = codec._pack(json.dumps(manifest).encode(), json.dumps(data).encode(), "")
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
