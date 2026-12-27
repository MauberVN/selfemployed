"""Step 10: the English interface.

What is checked here, and why it is checked this way:

* the catalog is complete and in step with the compiled file (no GNU gettext is needed to check it);
* no Russian text is left outside the translation machinery (a scan of the code and templates);
* every page really is English: all pages are rendered with the language switched to English
  and must contain no Cyrillic at all (the test data is Latin).  This catches a missing
  translation and an unwrapped text alike, whatever the way a text gets to the page.
"""

import ast
import io
import json
import re
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.formats import date_format

from accounts import passphrase
from backup import codec
from catalog.models import Service
from clients.models import Client
from orders.models import ArchivedOrder, Order
from orders.services import OrderItemData, change_status, create_order, delete_order
from preferences.models import Preferences
from preferences.store import get_preferences

from .pocompile import compile_mo, parse_po

ROOT = Path(settings.BASE_DIR)
PO = ROOT / "locale" / "en" / "LC_MESSAGES" / "django.po"
MO = PO.with_suffix(".mo")
CYRILLIC = re.compile("[А-Яа-яЁё]")
PLACEHOLDER = re.compile(r"%\([a-z_]+\)[sd]|%[sd]|<[^>]+>")
User = get_user_model()
PASSWORD = "river-stone-2026"
PHRASE = "amber heron quietly crosses seven rivers"


class CatalogTests(SimpleTestCase):
    def setUp(self):
        self.entries = [e for e in parse_po(PO.read_text(encoding="utf-8")) if e.msgid]

    def test_every_message_is_translated(self):
        empty = [e.msgid[:60] for e in self.entries if not e.msgstr and not any(e.plurals.values())]
        self.assertEqual(empty, [])

    def test_no_message_is_fuzzy(self):
        self.assertEqual([e.msgid[:60] for e in self.entries if e.fuzzy], [])

    def test_the_translation_keeps_the_placeholders_and_tags_of_the_original(self):
        wrong = [
            e.msgid[:60]
            for e in self.entries
            if e.msgstr
            and sorted(PLACEHOLDER.findall(e.msgid)) != sorted(PLACEHOLDER.findall(e.msgstr))
        ]
        self.assertEqual(wrong, [])

    def test_the_translation_has_no_russian_letters(self):
        # the only exception is the language switch, which names both languages on purpose
        russian = [
            e.msgid[:60]
            for e in self.entries
            # "Б" is the sign of the Belarusian ruble in every language
            if CYRILLIC.search(e.msgstr.replace("Б —", "")) and e.msgid != "Язык / Language"
        ]
        self.assertEqual(russian, [])

    def test_the_compiled_file_is_in_step_with_the_text_file(self):
        entries = parse_po(PO.read_text(encoding="utf-8"))
        self.assertEqual(
            MO.read_bytes(),
            compile_mo(entries),
            "locale/en/LC_MESSAGES/django.mo is out of date: run python scripts/compile_messages.py",
        )

    def test_the_catalog_is_loaded_by_django(self):
        with translation.override("en"):
            self.assertEqual(translation.gettext("Принят"), "Accepted")
        with translation.override("ru"):
            self.assertEqual(translation.gettext("Принят"), "Принят")


def _skip_dir(path: Path) -> bool:
    parts = path.relative_to(ROOT).parts
    return parts[0] in {"static", "scripts", "locale", "venv", ".venv"} or "migrations" in parts


class NoUnwrappedRussianTests(SimpleTestCase):
    # Demo data, test fixtures and the language names are data, not interface texts.
    PYTHON_EXEMPT = {
        "core/management/commands/seed_demo.py",
        "core/demo_data.py",
        "stats/sample_data.py",
        "selfemployed/settings.py",
        "preferences/models.py",  # Language.choices: language names in their own language
    }
    GETTEXT = {"_", "gettext", "gettext_lazy", "ngettext", "pgettext", "pgettext_lazy"}

    def test_python_code(self):
        found = []
        for path in sorted(ROOT.rglob("*.py")):
            rel = path.relative_to(ROOT).as_posix()
            if _skip_dir(path) or rel in self.PYTHON_EXEMPT:
                continue
            if path.name.startswith("test") or path.name == "tests.py":
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            allowed = set()
            for node in ast.walk(tree):
                if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    if node.body and isinstance(node.body[0], ast.Expr):
                        allowed.add(id(node.body[0].value))  # docstrings
                if isinstance(node, ast.Call):
                    func = node.func
                    name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
                    if name in self.GETTEXT:
                        allowed.update(id(child) for child in ast.walk(node))
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Constant)
                    and isinstance(node.value, str)
                    and CYRILLIC.search(node.value)
                    and node.value != "Б"  # the sign of the ruble
                    and id(node) not in allowed
                ):
                    found.append(f"{rel}:{node.lineno}: {node.value[:50]!r}")
        self.assertEqual(found, [], "Russian text outside gettext")

    def test_templates(self):
        found = []
        for path in sorted(ROOT.rglob("*.html")):
            if _skip_dir(path):
                continue
            text = path.read_text(encoding="utf-8")
            text = re.sub(r"{#.*?#}", "", text, flags=re.S)
            text = re.sub(r"{%\s*comment.*?endcomment\s*%}", "", text, flags=re.S)
            text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
            text = re.sub(r"{%\s*blocktrans.*?endblocktrans\s*%}", "", text, flags=re.S)
            text = re.sub(r"{%\s*trans\s+(\"[^\"]*\"|'[^']*')[^%]*%}", "", text)
            for number, line in enumerate(text.splitlines(), start=1):
                if CYRILLIC.search(line):
                    found.append(f"{path.relative_to(ROOT).as_posix()}:{number}: {line.strip()[:60]}")
        self.assertEqual(found, [], "Russian text outside {% trans %}")

    def test_javascript_has_no_texts_of_its_own(self):
        found = [
            p.name
            for p in (ROOT / "static" / "js").glob("*.js")
            if CYRILLIC.search(p.read_text(encoding="utf-8"))
        ]
        self.assertEqual(found, [])


class EnglishInterfaceBase(TestCase):
    """The owner is signed in, the language of the settings is English, the data is Latin."""

    def setUp(self):
        Preferences.objects.update(language="en")
        self.owner = User.objects.create_user("owner", password=PASSWORD)
        passphrase.set_passphrase(PHRASE)
        self.client.force_login(self.owner)

        self.diagnostics = Service.objects.create(
            name="Diagnostics", price=Decimal("25.00"), estimated_duration=timedelta(hours=1)
        )
        self.advice = Service.objects.create(name="Advice", price=Decimal("20.00"), estimated_duration=timedelta(hours=1))
        self.dormant = Service.objects.create(name="Old service", price=Decimal("5.00"), is_active=False, estimated_duration=timedelta(hours=1))
        self.alex = Client.objects.create(phone="+375291234567", name="Alex Smith")
        self.nameless = Client.objects.create(phone="+375331112233")

        now = timezone.now()
        self.accepted = create_order(
            self.alex, [OrderItemData(self.diagnostics, 2)], description="Check the laptop"
        )
        self.overdue = create_order(
            self.alex,
            [OrderItemData(self.diagnostics, 1)],
            accepted_at=now - timedelta(days=10),
            planned_at=now - timedelta(days=5),
        )
        self.completed = create_order(self.alex, [OrderItemData(self.advice, 1)])
        change_status(self.completed.pk, Order.Status.COMPLETED)
        self.canceled = create_order(self.nameless, [OrderItemData(self.advice, 3)])
        change_status(self.canceled.pk, Order.Status.CANCELED)
        closed = create_order(self.alex, [OrderItemData(self.diagnostics, 1)])
        change_status(closed.pk, Order.Status.COMPLETED)
        self.archived = delete_order(closed, archive=True)

    def assertEnglish(self, response, label=""):
        html = response.content.decode("utf-8")
        # the language switch names both languages on purpose
        html = html.replace("Русский", "").replace("Язык", "")
        html = re.sub(r"(?<![А-Яа-яЁё])Б(?![А-Яа-яЁё])", "", html)  # the sign of the ruble
        left = sorted(set(re.findall(r"[^<>\n]{0,30}[А-Яа-яЁё][^<>\n]{0,30}", html)))
        self.assertEqual(left, [], f"Russian text on the page {label}")


class EnglishPagesTests(EnglishInterfaceBase):
    def pages(self):
        return {
            "clients": reverse("clients:list"),
            "clients, search": reverse("clients:list") + "?q=nobody",
            "client": reverse("clients:detail", args=[self.alex.pk]),
            "client (nameless)": reverse("clients:detail", args=[self.nameless.pk]),
            "client, new": reverse("clients:create"),
            "client, edit": reverse("clients:edit", args=[self.alex.pk]),
            "client, delete": reverse("clients:delete", args=[self.alex.pk]),
            "client, delete (no orders)": reverse(
                "clients:delete", args=[Client.objects.create(phone="+375441112233").pk]
            ),
            "services": reverse("catalog:list"),
            "service, new": reverse("catalog:create"),
            "service, edit": reverse("catalog:edit", args=[self.diagnostics.pk]),
            "service, delete (used)": reverse("catalog:delete", args=[self.diagnostics.pk]),
            "service, delete (unused)": reverse("catalog:delete", args=[self.dormant.pk]),
            "orders": reverse("orders:index"),
            "orders, by deadline": reverse("orders:index") + "?sort=deadline",
            "order, new": reverse("orders:create"),
            "calendar": reverse("orders:calendar"),
            "archive": reverse("orders:archive"),
            "archive, delete": reverse("orders:archive_delete", args=[self.archived.pk]),
            "order, accepted": reverse("orders:detail", args=[self.accepted.pk]),
            "order, overdue": reverse("orders:detail", args=[self.overdue.pk]),
            "order, completed": reverse("orders:detail", args=[self.completed.pk]),
            "order, canceled": reverse("orders:detail", args=[self.canceled.pk]),
            "order, edit": reverse("orders:edit", args=[self.accepted.pk]),
            "order, delete (accepted)": reverse("orders:delete", args=[self.accepted.pk]),
            "order, delete (completed)": reverse("orders:delete", args=[self.completed.pk]),
            "statistics": reverse("stats:index"),
            "statistics, all time": reverse("stats:index") + "?preset=all",
            "statistics, bad period": reverse("stats:index") + "?from=2026-12-31&to=2026-01-01",
            "settings": reverse("preferences:index"),
            "settings, password": reverse("preferences:password"),
            "settings, passphrase": reverse("preferences:passphrase"),
            "backup": reverse("backup:index"),
        }

    def test_every_page_is_english(self):
        for label, url in self.pages().items():
            with self.subTest(page=label):
                response = self.client.get(url, follow=True)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Content-Language"], "en")
                self.assertIn('<html lang="en"', response.content.decode())
                self.assertEnglish(response, label)

    def test_the_calendar_gets_the_english_locale_and_no_russian_script(self):
        html = self.client.get(reverse("orders:calendar")).content.decode()
        config = json.loads(re.search(r'id="calendar-config"[^>]*>(.*?)</script>', html, re.S).group(1))
        self.assertEqual(config["locale"], "en")
        self.assertNotIn("locales/ru.global", html)
        self.assertEqual(config["labels"]["today"], "Today")

    def test_the_calendar_events_are_english(self):
        url = reverse("orders:calendar_events")
        response = self.client.get(url, {"start": "2026-11-01T00:00:00", "end": "2027-02-01T00:00:00"})
        self.assertEqual(response.status_code, 200)
        self.assertEnglish(response)

    def test_the_price_list_is_english(self):
        response = self.client.get(reverse("catalog:price_list"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("Price-list-", response["Content-Disposition"])
        self.assertTrue(response.content.startswith(b"%PDF"))

    def test_error_pages_and_messages_are_english(self):
        response = self.client.get("/no/such/page/")
        self.assertEqual(response.status_code, 404)
        self.assertEnglish(response)

    def test_validation_errors_are_english(self):
        cases = [
            ("clients:create", {"phone": "12", "name": ""}),
            ("catalog:create", {"name": "", "price": "x"}),
            ("orders:create", {}),
            ("preferences:index", {"language": "en", "currency_choice": "__custom__", "currency_custom": "a b"}),
            ("preferences:password", {"current_password": "bad", "new_password1": "1", "new_password2": "2"}),
            ("backup:import", {}),  # answers 400 with the form errors
        ]
        for name, data in cases:
            with self.subTest(page=name):
                response = self.client.post(reverse(name), data, follow=True)
                self.assertIn(response.status_code, (200, 400))
                self.assertEnglish(response, name)

    def test_status_change_and_deletion_messages_are_english(self):
        self.client.post(reverse("orders:status", args=[self.accepted.pk]), {"status": "completed"}, follow=True)
        response = self.client.post(
            reverse("orders:delete", args=[self.completed.pk]), {"mode": "archive"}, follow=True
        )
        self.assertEnglish(response)
        self.assertContains(response, "saved to the archive")

    def test_login_and_recovery_pages_are_english(self):
        anonymous = self.client_class()
        for name in ("accounts:login", "accounts:forgot"):
            with self.subTest(page=name):
                response = anonymous.get(reverse(name))
                self.assertEqual(response.status_code, 200)
                self.assertEnglish(response, name)
        response = anonymous.post(reverse("accounts:login"), {"username": "owner", "password": "wrong"})
        self.assertEnglish(response)

    def test_the_demo_data_can_be_english(self):
        Order.objects.all().delete()
        ArchivedOrder.objects.all().delete()
        Client.objects.all().delete()
        Service.objects.all().delete()
        call_command("seed_demo", "--orders", "30", "--months", "3", verbosity=0)
        self.assertEqual(get_preferences().language, "en")
        names = list(Service.objects.values_list("name", flat=True))
        self.assertFalse(any(CYRILLIC.search(name) for name in names), names)


class LanguageSettingTests(EnglishInterfaceBase):
    def test_the_default_is_russian(self):
        self.assertEqual(Preferences._meta.get_field("language").default, "ru")

    def test_the_settings_page_offers_both_languages_by_their_own_names(self):
        html = self.client.get(reverse("preferences:index")).content.decode()
        self.assertIn(">Русский<", html)
        self.assertIn(">English<", html)

    def test_switching_to_russian_and_back_takes_effect_at_once(self):
        from preferences.tests import form_data

        response = self.client.post(
            reverse("preferences:index"), form_data(language="ru"), follow=True
        )
        self.assertEqual(get_preferences().language, "ru")
        self.assertContains(response, "Изменения настроек сохранены")  # the message is in the NEW language
        self.assertContains(response, '<html lang="ru"')
        response = self.client.post(reverse("preferences:index"), form_data(language="en"), follow=True)
        self.assertContains(response, "The changes to the settings are saved")
        self.assertContains(response, '<html lang="en"')

    def test_an_unknown_language_is_rejected(self):
        from preferences.tests import form_data

        response = self.client.post(reverse("preferences:index"), form_data(language="de"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(get_preferences().language, "en")

    def test_the_database_refuses_an_unknown_language(self):
        from django.db import IntegrityError, transaction

        with self.assertRaises(IntegrityError), transaction.atomic():
            Preferences.objects.update(language="de")

    def test_an_unknown_language_in_the_row_falls_back_to_the_default(self):
        from preferences.middleware import supported_language

        self.assertEqual(supported_language("de"), "ru")
        self.assertEqual(supported_language("en"), "en")

    def test_the_language_of_a_request_does_not_leak_into_the_next_one(self):
        self.client.get(reverse("clients:list"))
        self.assertEqual(translation.get_language(), settings.LANGUAGE_CODE)

    def test_the_language_choices_match_the_settings_of_the_project(self):
        self.assertEqual(
            list(Preferences.Language.values), [code for code, _name in settings.LANGUAGES]
        )

    def test_the_language_does_not_change_the_currency_or_the_decimal_mark(self):
        prefs = get_preferences()
        self.assertEqual((prefs.currency_symbol, prefs.decimal_separator), ("Б", "comma"))
        html = self.client.get(reverse("catalog:list")).content.decode()
        self.assertRegex(html, r"25,00\s*Б")  # English text, the amounts still follow the settings


class FirstLaunchLanguageTests(TestCase):
    def test_the_wizard_can_be_switched_to_english(self):
        page = self.client.get(reverse("accounts:setup"))
        self.assertContains(page, ">English<")
        response = self.client.post(
            reverse("accounts:setup_language"),
            {"language": "en", "next": reverse("accounts:setup")},
        )
        self.assertRedirects(response, reverse("accounts:setup"))
        self.assertEqual(get_preferences().language, "en")
        page = self.client.get(reverse("accounts:setup"))
        self.assertContains(page, "Set a password")
        self.assertContains(page, '<html lang="en"')

    def test_the_second_step_keeps_the_step(self):
        response = self.client.post(
            reverse("accounts:setup_language"),
            {"language": "en", "next": reverse("accounts:setup_passphrase")},
        )
        self.assertEqual(response["Location"], reverse("accounts:setup_passphrase"))

    def test_the_return_address_cannot_be_an_outside_one(self):
        response = self.client.post(
            reverse("accounts:setup_language"), {"language": "en", "next": "https://evil.example/"}
        )
        self.assertEqual(response["Location"], reverse("accounts:setup"))

    def test_an_unknown_language_is_ignored(self):
        self.client.post(reverse("accounts:setup_language"), {"language": "de"})
        self.assertEqual(get_preferences().language, "ru")

    def test_only_post_is_allowed(self):
        self.assertEqual(self.client.get(reverse("accounts:setup_language")).status_code, 405)

    def test_once_the_owner_exists_the_wizard_cannot_change_the_language(self):
        User.objects.create_user("owner", password=PASSWORD)
        response = self.client.post(reverse("accounts:setup_language"), {"language": "en"})
        self.assertRedirects(response, reverse("accounts:login"))
        self.assertEqual(get_preferences().language, "ru")

    def test_the_wizard_pages_are_english_without_russian_text(self):
        self.client.post(reverse("accounts:setup_language"), {"language": "en"})
        for name in ("accounts:setup", "accounts:setup_passphrase"):
            html = self.client.get(reverse(name), follow=True).content.decode()
            html = re.sub(r"(?<![А-Яа-яЁё])Б(?![А-Яа-яЁё])", "", html.replace("Русский", "").replace("Язык", ""))
            self.assertIsNone(CYRILLIC.search(html), name)


class FormatTests(SimpleTestCase):
    WHEN = datetime(2026, 12, 5, 14, 30)

    def test_english_dates_name_the_month_and_use_the_24_hour_clock(self):
        with translation.override("en"):
            self.assertEqual(date_format(self.WHEN, "SHORT_DATETIME_FORMAT"), "5 Dec 2026, 14:30")
            self.assertEqual(date_format(self.WHEN, "SHORT_DATE_FORMAT"), "5 Dec 2026")
            self.assertEqual(date_format(self.WHEN, "DATE_FORMAT"), "5 December 2026")

    def test_russian_dates_are_unchanged(self):
        with translation.override("ru"):
            self.assertEqual(date_format(self.WHEN, "SHORT_DATETIME_FORMAT"), "05.12.2026 14:30")

    def test_the_short_month_label_of_the_statistics(self):
        from stats.views import _short_label

        with translation.override("en"):
            self.assertEqual(_short_label(self.WHEN.date(), "month"), "Dec 2026")
        with translation.override("ru"):
            self.assertEqual(_short_label(self.WHEN.date(), "month"), "дек 2026")


class PercentTests(TestCase):
    def test_percent_follows_the_language_and_the_decimal_mark_of_the_settings(self):
        from core.templatetags.ui import percent

        with translation.override("ru"):
            self.assertEqual(percent(Decimal("0.875")), "87,5\u00a0%")
        with translation.override("en"):
            self.assertEqual(percent(Decimal("0.875")), "87,5%")
            self.assertEqual(percent(Decimal("1")), "100%")
        Preferences.objects.update(decimal_separator="point")
        with translation.override("en"):
            self.assertEqual(percent(Decimal("0.875")), "87.5%")


class AmountInputTests(EnglishInterfaceBase):
    def test_a_price_is_accepted_with_a_comma_or_a_point_in_english(self):
        for typed, saved in (("12,50", "12.50"), ("12.5", "12.50"), ("1 250,5", "1250.50")):
            with self.subTest(typed=typed):
                self.client.post(reverse("catalog:create"), {"name": f"S {typed}", "price": typed, "hours": "1"})
                self.assertEqual(Service.objects.get(name=f"S {typed}").price, Decimal(saved))

    def test_garbage_is_still_rejected(self):
        response = self.client.post(reverse("catalog:create"), {"name": "Bad", "price": "12,5,5"})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Service.objects.filter(name="Bad").exists())


class BackupLanguageTests(EnglishInterfaceBase):
    def test_an_archive_without_the_language_keeps_the_current_language(self):
        raw = codec.build_backup()

        def drop_language(manifest, data):
            for row in data[codec.SETTINGS_KEY]:
                row.pop("language", None)

        manifest, data = codec.read_archive(raw)
        drop_language(manifest, data)
        old = codec._pack(manifest, data)
        codec.restore_backup(old)
        self.assertEqual(get_preferences().language, "en")

    def test_an_archive_with_the_language_restores_it(self):
        Preferences.objects.update(language="ru")
        raw = codec.build_backup()
        Preferences.objects.update(language="en")
        codec.restore_backup(raw)
        self.assertEqual(get_preferences().language, "ru")
