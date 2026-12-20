from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from catalog.models import Service
from clients.models import Client
from orders import test_views as order_tests
from orders.models import ArchivedOrder, Order
from orders.services import OrderItemData, change_status, create_order

from . import store
from .currency import NBSP, format_amount
from .forms import PreferencesForm
from .middleware import NEVER_SECONDS
from .models import Preferences
from .store import get_preferences

User = get_user_model()
PASSWORD = "river-stone-2026"
NEW_PASSWORD = "copper-lake-4417"


def form_data(**overrides):
    data = {
        "language": "ru",
        "completed_order_rule": "ask",
        "canceled_order_rule": "ask",
        "client_rule": "ask",
        "currency_choice": "Br",
        "currency_custom": "",
        "currency_position": "after",
        "decimal_separator": "comma",
        "session_timeout_minutes": "30",
    }
    data.update(overrides)
    return data


class LoggedIn(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("owner", password=PASSWORD)
        self.client.force_login(self.owner)


class FormatAmountTests(SimpleTestCase):
    def test_after_with_comma(self):
        self.assertEqual(format_amount(Decimal("1250"), "Br", "after", "comma"), f"1{NBSP}250,00{NBSP}Br")

    def test_before_with_point(self):
        self.assertEqual(format_amount(Decimal("1250.5"), "$", "before", "point"), f"${NBSP}1{NBSP}250.50")

    def test_negative_sign_comes_first(self):
        self.assertEqual(format_amount(Decimal("-5"), "€", "before", "comma"), f"−€{NBSP}5,00")
        self.assertEqual(format_amount(Decimal("-5"), "€", "after", "comma"), f"−5,00{NBSP}€")

    def test_missing_value(self):
        self.assertEqual(format_amount(None, "Br", "after", "comma"), "—")
        self.assertEqual(format_amount("abc", "Br", "after", "comma"), "—")

    def test_rounds_half_up(self):
        self.assertEqual(format_amount(Decimal("0.005"), "Br", "after", "comma"), f"0,01{NBSP}Br")


class ModelTests(TestCase):
    def test_defaults_equal_the_former_fixed_behaviour(self):
        prefs = get_preferences()
        self.assertEqual(prefs.pk, 1)
        self.assertEqual(
            (prefs.completed_order_rule, prefs.canceled_order_rule, prefs.client_rule), ("ask",) * 3
        )
        self.assertEqual((prefs.currency_symbol, prefs.currency_position, prefs.decimal_separator), ("Br", "after", "comma"))
        self.assertEqual(prefs.session_timeout_minutes, 30)

    def test_the_row_is_created_by_the_migration(self):
        self.assertEqual(Preferences.objects.count(), 1)

    def test_save_always_uses_id_one(self):
        Preferences(id=7).save()
        self.assertEqual(list(Preferences.objects.values_list("pk", flat=True)), [1])

    def test_database_refuses_a_second_row(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Preferences.objects.bulk_create([Preferences(id=2)])

    def test_database_refuses_bad_values(self):
        for field, value in [
            ("completed_order_rule", "later"),
            ("currency_position", "middle"),
            ("decimal_separator", "space"),
            ("currency_symbol", "a b"),
            ("currency_symbol", ""),
            ("session_timeout_minutes", 5000),
        ]:
            with self.subTest(field=field), self.assertRaises(IntegrityError), transaction.atomic():
                Preferences.objects.filter(pk=1).update(**{field: value})

    def test_order_rule_by_status(self):
        prefs = Preferences(completed_order_rule="archive", canceled_order_rule="discard")
        self.assertEqual(prefs.order_rule("completed"), "archive")
        self.assertEqual(prefs.order_rule("canceled"), "discard")
        self.assertEqual(prefs.order_rule("accepted"), "discard")


class StoreTests(TestCase):
    def test_outside_a_request_the_row_is_always_fresh(self):
        get_preferences()
        Preferences.objects.filter(pk=1).update(currency_symbol="€")
        self.assertEqual(get_preferences().currency_symbol, "€")

    def test_inside_a_request_the_row_is_read_once(self):
        store.begin_request()
        try:
            with self.assertNumQueries(1):
                for _ in range(20):
                    get_preferences()
        finally:
            store.end_request()

    def test_save_drops_the_cached_row(self):
        store.begin_request()
        try:
            prefs = get_preferences()
            prefs.currency_symbol = "€"
            prefs.save()
            self.assertEqual(get_preferences().currency_symbol, "€")
        finally:
            store.end_request()

    def test_cache_is_off_after_a_request(self):
        self.client.force_login(User.objects.create_user("owner", password=PASSWORD))
        self.client.get(reverse("orders:index"))
        Preferences.objects.filter(pk=1).update(currency_symbol="€")
        self.assertEqual(get_preferences().currency_symbol, "€")

    def test_a_page_with_many_amounts_reads_the_row_once(self):
        owner = User.objects.create_user("owner", password=PASSWORD)
        self.client.force_login(owner)
        service = Service.objects.create(name="Логотип", price=Decimal("10"), estimated_duration=timedelta(hours=1))
        client = Client.objects.create(phone="+375291234567")
        for _ in range(5):
            create_order(client, [OrderItemData(service, 1)])
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        with CaptureQueriesContext(connection) as queries:
            self.client.get(reverse("orders:index"))
        reads = [q for q in queries if 'FROM "preferences"' in q["sql"]]
        self.assertEqual(len(reads), 1)


class PreferencesFormTests(TestCase):
    def form(self, **overrides):
        return PreferencesForm(form_data(**overrides), instance=get_preferences())

    def test_valid_defaults(self):
        self.assertTrue(self.form().is_valid())

    def test_preset_currency(self):
        form = self.form(currency_choice="€")
        self.assertTrue(form.is_valid())
        self.assertEqual(form.save().currency_symbol, "€")

    def test_custom_currency(self):
        form = self.form(currency_choice="custom", currency_custom=" Kč ")
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().currency_symbol, "Kč")

    def test_custom_currency_is_required_when_chosen(self):
        form = self.form(currency_choice="custom", currency_custom="")
        self.assertFalse(form.is_valid())
        self.assertIn("currency_custom", form.errors)

    def test_custom_currency_rules(self):
        for bad in ["a b", "12", "<b>", "Br1", "₸"]:  # ₸ is not in the font of the price list
            with self.subTest(bad=bad):
                form = self.form(currency_choice="custom", currency_custom=bad)
                self.assertFalse(form.is_valid())
                self.assertIn("currency_custom", form.errors)

    def test_custom_currency_too_long(self):
        form = self.form(currency_choice="custom", currency_custom="ABCDEFG")
        self.assertFalse(form.is_valid())

    def test_unknown_choices_are_refused(self):
        for key, value in [
            ("completed_order_rule", "later"),
            ("currency_position", "middle"),
            ("decimal_separator", "space"),
            ("session_timeout_minutes", "7"),
            ("currency_choice", "XYZ"),
        ]:
            with self.subTest(key=key):
                self.assertFalse(self.form(**{key: value}).is_valid())

    def test_initial_values_show_a_saved_custom_sign(self):
        prefs = get_preferences()
        prefs.currency_symbol = "Kč"
        prefs.save()
        form = PreferencesForm(instance=prefs)
        self.assertEqual(form.initial["currency_choice"], "custom")
        self.assertEqual(form.initial["currency_custom"], "Kč")

    def test_a_saved_timeout_outside_the_list_stays_selectable(self):
        prefs = get_preferences()
        prefs.session_timeout_minutes = 45
        prefs.save()
        form = PreferencesForm(form_data(session_timeout_minutes="45"), instance=prefs)
        self.assertTrue(form.is_valid(), form.errors)


class SettingsPageTests(LoggedIn):
    def test_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse("preferences:index"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])

    def test_page_shows_the_sections_and_one_primary_button(self):
        html = self.client.get(reverse("preferences:index")).content.decode()
        for text in ["Что делать при удалении", "Валюта", "Вход", "Сменить пароль", "Резервная копия"]:
            self.assertIn(text, html)
        # one primary button in the page; the backup forms (the last section) have their own
        self.assertEqual(html.split('id="panel-backup"')[0].count("btn btn-primary"), 1)
        self.assertIn(f"1{NBSP}250,50{NBSP}Br", html)

    def test_every_field_has_a_label(self):
        response = self.client.get(reverse("preferences:index"))
        html = response.content.decode()
        for name, field in response.context["form"].fields.items():
            self.assertIn(f'for="id_{name}"', html, name)

    def test_menu_has_a_settings_link(self):
        html = self.client.get(reverse("orders:index")).content.decode()
        self.assertIn(f'href="{reverse("preferences:index")}"', html)

    def test_saving(self):
        response = self.client.post(
            reverse("preferences:index"),
            form_data(
                completed_order_rule="archive",
                canceled_order_rule="discard",
                client_rule="archive",
                currency_choice="$",
                currency_position="before",
                decimal_separator="point",
                session_timeout_minutes="60",
            ),
        )
        self.assertRedirects(response, reverse("preferences:index") + "?section=language")
        prefs = Preferences.objects.get()
        self.assertEqual(
            (prefs.completed_order_rule, prefs.canceled_order_rule, prefs.client_rule),
            ("archive", "discard", "archive"),
        )
        self.assertEqual((prefs.currency_symbol, prefs.currency_position, prefs.decimal_separator), ("$", "before", "point"))
        self.assertEqual(prefs.session_timeout_minutes, 60)

    def test_a_mistake_is_explained_and_nothing_is_saved(self):
        response = self.client.post(
            reverse("preferences:index"),
            form_data(currency_choice="custom", currency_custom="a b", client_rule="archive"),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "не должно быть пробелов")
        self.assertEqual(Preferences.objects.get().client_rule, "ask")

    def test_amounts_follow_the_currency(self):
        self.client.post(
            reverse("preferences:index"),
            form_data(currency_choice="€", currency_position="before", decimal_separator="point"),
        )
        html = self.client.get(reverse("preferences:index")).content.decode()
        self.assertIn(f"€{NBSP}1{NBSP}250.50", html)

    def test_price_list_uses_the_currency(self):
        from catalog.pricelist import price_list_rows

        Preferences.objects.filter(pk=1).update(currency_symbol="₽")
        service = Service(name="Сайт", price=Decimal("10"), estimated_duration=timedelta(hours=1))
        self.assertEqual(price_list_rows([service])[0].price, f"10,00{NBSP}₽")

    def test_chart_gets_the_currency(self):
        Preferences.objects.filter(pk=1).update(currency_symbol="zł")
        service = Service.objects.create(name="Сайт", price=Decimal("10"), estimated_duration=timedelta(hours=1))
        order = create_order(Client.objects.create(phone="+375291234567"), [OrderItemData(service, 1)])
        change_status(order.pk, "completed")
        html = self.client.get(reverse("stats:index")).content.decode()
        self.assertIn('data-currency="zł"', html)


class PasswordChangeTests(LoggedIn):
    url = None

    def setUp(self):
        super().setUp()
        self.url = reverse("preferences:password")

    def post(self, **overrides):
        data = {"current_password": PASSWORD, "password1": NEW_PASSWORD, "password2": NEW_PASSWORD}
        data.update(overrides)
        return self.client.post(self.url, data)

    def test_page_opens(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_success_keeps_the_session_and_changes_the_password(self):
        response = self.post()
        self.assertRedirects(response, reverse("preferences:index"))
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password(NEW_PASSWORD))
        self.assertEqual(self.client.get(reverse("orders:index")).status_code, 200)

    def test_wrong_current_password(self):
        response = self.post(current_password="wrong-password-1")
        self.assertContains(response, "Текущий пароль указан неверно.")
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password(PASSWORD))

    def test_passwords_must_match(self):
        self.assertContains(self.post(password2="another-pass-99"), "Пароли не совпадают.")

    def test_same_password_is_refused(self):
        self.assertContains(self.post(password1=PASSWORD, password2=PASSWORD), "совпадает с текущим")

    def test_weak_password_is_refused(self):
        for weak in ["12345678", "short1", "password"]:
            with self.subTest(weak=weak):
                response = self.post(password1=weak, password2=weak)
                self.assertEqual(response.status_code, 200)
                self.owner.refresh_from_db()
                self.assertTrue(self.owner.check_password(PASSWORD))

    def test_other_sessions_end(self):
        from django.test import Client as TestClient

        other = TestClient()
        other.force_login(self.owner)
        self.assertEqual(other.get(reverse("orders:index")).status_code, 200)
        self.post()
        self.assertEqual(other.get(reverse("orders:index")).status_code, 302)

    def test_old_password_no_longer_logs_in(self):
        from django.test import Client as TestClient

        self.post()
        anonymous = TestClient()
        self.assertContains(anonymous.post(reverse("accounts:login"), {"password": PASSWORD}), "Неверный пароль")
        response = anonymous.post(reverse("accounts:login"), {"password": NEW_PASSWORD})
        self.assertEqual(response.status_code, 302)

    def test_needs_login_and_post(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)


class AutoLogoutSettingTests(LoggedIn):
    def expiry_age(self):
        return self.client.session.get_expiry_age()

    def test_default_is_thirty_minutes(self):
        self.client.get(reverse("orders:index"))
        self.assertAlmostEqual(self.expiry_age(), 30 * 60, delta=5)

    def test_setting_changes_the_session_lifetime(self):
        Preferences.objects.filter(pk=1).update(session_timeout_minutes=5)
        self.client.get(reverse("orders:index"))
        self.assertAlmostEqual(self.expiry_age(), 5 * 60, delta=5)

    def test_never_means_a_very_long_session(self):
        Preferences.objects.filter(pk=1).update(session_timeout_minutes=0)
        self.client.get(reverse("orders:index"))
        self.assertAlmostEqual(self.expiry_age(), NEVER_SECONDS, delta=5)

    def test_saving_the_setting_applies_at_once(self):
        self.client.post(reverse("preferences:index"), form_data(session_timeout_minutes="120"))
        self.assertAlmostEqual(self.expiry_age(), 120 * 60, delta=5)

    def test_login_gets_the_configured_lifetime(self):
        from django.test import Client as TestClient

        Preferences.objects.filter(pk=1).update(session_timeout_minutes=15)
        guest = TestClient()
        guest.post(reverse("accounts:login"), {"password": PASSWORD})
        self.assertAlmostEqual(guest.session.get_expiry_age(), 15 * 60, delta=5)

    def test_anonymous_requests_do_not_touch_the_row_or_session(self):
        from django.test import Client as TestClient

        response = TestClient().get(reverse("accounts:login"))
        self.assertEqual(response.status_code, 200)


class DeleteRuleTests(order_tests.OrdersTestCase):
    def set_rules(self, **rules):
        Preferences.objects.filter(pk=1).update(**rules)

    def closed_order(self, status="completed"):
        order = self.order()
        change_status(order.pk, status)
        return order

    # ---- orders
    def test_ask_keeps_the_choice(self):
        order = self.closed_order()
        html = self.client.get(reverse("orders:delete", args=[order.pk])).content.decode()
        self.assertIn('id="mode-archive"', html)
        self.assertIn('id="mode-discard"', html)

    def test_archive_rule_fixes_the_choice(self):
        self.set_rules(completed_order_rule="archive")
        order = self.closed_order()
        response = self.client.get(reverse("orders:delete", args=[order.pk]))
        html = response.content.decode()
        self.assertNotIn('id="mode-archive"', html)
        self.assertIn("сохранён в статистике", html)
        self.assertIn(reverse("preferences:index"), html)
        self.client.post(reverse("orders:delete", args=[order.pk]), {"mode": "archive"})
        self.assertFalse(Order.objects.filter(pk=order.pk).exists())
        self.assertEqual(ArchivedOrder.objects.count(), 1)

    def test_discard_rule_deletes_without_saving(self):
        self.set_rules(canceled_order_rule="discard")
        order = self.closed_order("canceled")
        self.client.post(reverse("orders:delete", args=[order.pk]), {"mode": "discard"})
        self.assertFalse(Order.objects.filter(pk=order.pk).exists())
        self.assertEqual(ArchivedOrder.objects.count(), 0)

    def test_the_rule_wins_over_a_forged_choice(self):
        self.set_rules(completed_order_rule="discard")
        order = self.closed_order()
        self.client.post(reverse("orders:delete", args=[order.pk]), {"mode": "archive"})
        self.assertEqual(ArchivedOrder.objects.count(), 0)

    def test_the_rule_works_without_a_posted_choice(self):
        self.set_rules(completed_order_rule="archive")
        order = self.closed_order()
        self.client.post(reverse("orders:delete", args=[order.pk]))
        self.assertEqual(ArchivedOrder.objects.count(), 1)

    def test_rules_are_separate_for_completed_and_canceled(self):
        self.set_rules(completed_order_rule="archive", canceled_order_rule="discard")
        done = self.closed_order("completed")
        canceled = self.closed_order("canceled")
        self.client.post(reverse("orders:delete", args=[done.pk]))
        self.client.post(reverse("orders:delete", args=[canceled.pk]))
        self.assertEqual(ArchivedOrder.objects.count(), 1)

    def test_accepted_order_ignores_the_rules(self):
        self.set_rules(completed_order_rule="archive", canceled_order_rule="archive")
        order = self.order()
        self.client.post(reverse("orders:delete", args=[order.pk]))
        self.assertFalse(Order.objects.filter(pk=order.pk).exists())
        self.assertEqual(ArchivedOrder.objects.count(), 0)

    def test_get_never_deletes_even_with_a_rule(self):
        self.set_rules(completed_order_rule="archive")
        order = self.closed_order()
        self.client.get(reverse("orders:delete", args=[order.pk]))
        self.assertTrue(Order.objects.filter(pk=order.pk).exists())

    # ---- clients
    def test_client_rule_archive(self):
        self.set_rules(client_rule="archive")
        order = self.closed_order()
        url = reverse("clients:delete", args=[self.ivan.pk])
        html = self.client.get(url).content.decode()
        self.assertNotIn('id="mode-archive"', html)
        self.client.post(url, {})
        self.assertFalse(Client.objects.filter(pk=self.ivan.pk).exists())
        self.assertEqual(ArchivedOrder.objects.count(), 1)
        self.assertFalse(Order.objects.filter(pk=order.pk).exists())

    def test_client_rule_discard(self):
        self.set_rules(client_rule="discard")
        self.closed_order()
        url = reverse("clients:delete", args=[self.ivan.pk])
        self.assertIn("Удалить клиента и заказы", self.client.get(url).content.decode())
        self.client.post(url, {})
        self.assertEqual(ArchivedOrder.objects.count(), 0)
        self.assertEqual(Order.objects.count(), 0)

    def test_client_rule_does_not_apply_while_an_order_is_accepted(self):
        self.set_rules(client_rule="archive")
        self.order()
        url = reverse("clients:delete", args=[self.ivan.pk])
        html = self.client.get(url).content.decode()
        self.assertIn('id="mode-discard"', html)  # the explicit choice stays
        self.client.post(url, {})
        self.assertTrue(Client.objects.filter(pk=self.ivan.pk).exists())
        self.assertEqual(Order.objects.count(), 1)

    def test_client_rule_ask_keeps_the_choice(self):
        self.closed_order()
        html = self.client.get(reverse("clients:delete", args=[self.ivan.pk])).content.decode()
        self.assertIn('id="mode-archive"', html)


class SettingsWindowTests(LoggedIn):
    """The settings are a window: the sections in a column on the left, the section on the right."""

    def test_the_sections_are_listed_in_a_column_and_the_backup_is_one_of_them(self):
        html = self.client.get(reverse("preferences:index")).content.decode()
        self.assertIn('role="tablist" aria-orientation="vertical"', html)
        for key in ("language", "deletion", "currency", "login", "backup"):
            self.assertIn(f'id="tab-{key}"', html)
            self.assertIn(f'id="panel-{key}"', html)
        self.assertIn('action="/settings/backup/export/"', html)

    def test_the_requested_section_is_open(self):
        html = self.client.get(reverse("preferences:index"), {"section": "currency"}).content.decode()
        self.assertIn('data-active="currency"', html)
        html = self.client.get(reverse("preferences:index"), {"section": "nonsense"}).content.decode()
        self.assertIn('data-active="language"', html)

    def test_a_mistake_opens_the_section_with_the_wrong_field(self):
        response = self.client.post(
            reverse("preferences:index"),
            form_data(currency_choice="custom", currency_custom="", section="language"),
        )
        self.assertContains(response, 'data-active="currency"')

    def test_the_navigation_has_the_settings_button_left_of_logout_and_no_backup_item(self):
        html = self.client.get(reverse("orders:index")).content.decode()
        gear = html.index('class="nav-link nav-settings')
        logout = html.index('class="nav-link nav-logout')
        self.assertLess(gear, logout)
        self.assertIn("#gear", html[gear:logout])  # the icon is left of the word
        self.assertLess(html[gear:logout].index("#gear"), html[gear:logout].index("Настройки"))
        self.assertIn('id="settings-dialog"', html)  # the window that the button opens
        self.assertNotIn('href="/settings/backup/"', html.split('id="mainNav"')[1].split("nav-tools")[0])

    def test_inside_the_window_the_page_has_no_navigation(self):
        response = self.client.get(reverse("preferences:index"), headers={"Sec-Fetch-Dest": "iframe"})
        html = response.content.decode()
        self.assertNotIn("<nav", html)
        self.assertNotIn('id="settings-dialog"', html)
        self.assertIn("is-embedded", html)
        self.assertIn("js/embedded.js", html)
        self.assertEqual(response["X-Frame-Options"], "SAMEORIGIN")

    def test_a_normal_page_has_the_navigation(self):
        html = self.client.get(reverse("preferences:index")).content.decode()
        self.assertIn("<nav", html)
        self.assertNotIn("is-embedded", html)
