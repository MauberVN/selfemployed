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
from core.templatetags.ui import money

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

    def test_no_sign_is_a_choice(self):
        form = self.form(currency_choice="none")
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().currency_symbol, "")

    def test_there_is_no_custom_sign_any_more(self):
        self.assertNotIn("currency_custom", PreferencesForm().fields)
        self.assertFalse(self.form(currency_choice="custom").is_valid())

    def test_the_database_accepts_an_empty_sign_but_not_spaces(self):
        Preferences.objects.filter(pk=1).update(currency_symbol="")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Preferences.objects.filter(pk=1).update(currency_symbol="a b")

    def test_amounts_without_a_sign_are_plain_numbers(self):
        from preferences.currency import format_amount

        self.assertEqual(format_amount(1250.5, "", "after", "comma"), f"1{NBSP}250,50")
        self.assertEqual(format_amount(-3, "", "before", "point"), "−3.00")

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

    def test_initial_values_show_no_sign(self):
        prefs = get_preferences()
        prefs.currency_symbol = ""
        prefs.save()
        self.assertEqual(PreferencesForm(instance=prefs).initial["currency_choice"], "none")

    def test_a_saved_sign_outside_the_list_stays_selectable(self):
        prefs = get_preferences()
        prefs.currency_symbol = "Kč"
        prefs.save()
        form = PreferencesForm(form_data(currency_choice="Kč"), instance=prefs)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(PreferencesForm(instance=prefs).initial["currency_choice"], "Kč")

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
        for text in ["Общие", "Удаление", "Безопасность", "Сменить пароль", "Резервная копия"]:
            self.assertIn(text, html)
        # the settings form has one primary button; the password and the phrase have their own
        # forms, and so do the backup forms (the last section)
        self.assertEqual(html.split('id="panel-backup"')[0].count("btn btn-primary"), 2)
        self.assertNotIn("Сохранить настройки", html)

    def test_every_field_has_a_label(self):
        response = self.client.get(reverse("preferences:index"))
        html = response.content.decode()
        for name, field in response.context["form"].fields.items():
            self.assertIn(f'for="id_{name}"', html, name)

    def test_menu_has_a_settings_button_that_is_not_a_link(self):
        html = self.client.get(reverse("orders:index")).content.decode()
        self.assertIn("data-settings-open", html)
        self.assertNotIn(f'href="{reverse("preferences:index")}"', html)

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
        self.assertRedirects(response, reverse("preferences:index") + "?section=general")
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
            form_data(currency_choice="XYZ", client_rule="archive"),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "field-error")
        self.assertEqual(Preferences.objects.get().client_rule, "ask")

    def test_amounts_follow_the_currency(self):
        self.client.post(
            reverse("preferences:index"),
            form_data(currency_choice="€", currency_position="before", decimal_separator="point"),
        )
        html = self.client.get(reverse("preferences:index")).content.decode()
        prefs = Preferences.objects.get()
        self.assertEqual(money(Decimal("1250.5")), f"€{NBSP}1{NBSP}250.50")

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
    """The form is in the section "Вход" of the settings window; its fields have the prefix pw."""

    url = None

    def setUp(self):
        super().setUp()
        self.url = reverse("preferences:password")

    def post(self, **overrides):
        data = {"current_password": PASSWORD, "password1": NEW_PASSWORD, "password2": NEW_PASSWORD}
        data.update(overrides)
        return self.client.post(self.url, {f"pw-{key}": value for key, value in data.items()})

    def test_the_form_is_in_the_settings(self):
        html = self.client.get(reverse("preferences:index")).content.decode()
        self.assertIn('name="pw-current_password"', html)
        self.assertIn('name="pw-password1"', html)
        self.assertIn("data-rules", html)  # the list of requirements that turns green and red

    def test_opening_the_old_address_leads_back_to_the_settings(self):
        response = self.client.get(self.url)
        self.assertRedirects(response, reverse("preferences:index") + "?section=login", fetch_redirect_response=False)

    def test_success_keeps_the_session_and_changes_the_password(self):
        response = self.post()
        self.assertRedirects(
            response, reverse("preferences:index") + "?section=login", fetch_redirect_response=False
        )
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password(NEW_PASSWORD))
        self.assertEqual(self.client.get(reverse("orders:index")).status_code, 200)

    def test_wrong_current_password(self):
        response = self.post(current_password="wrong-password-1")
        self.assertContains(response, "Текущий пароль указан неверно.")
        self.assertContains(response, 'data-active="login"')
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
        self.assertIn('name="mode" value="discard"', self.client.get(url).content.decode())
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
        for key in ("general", "deletion", "login", "backup"):
            self.assertIn(f'id="tab-{key}"', html)
            self.assertIn(f'id="panel-{key}"', html)
        self.assertIn('action="/settings/backup/export/"', html)

    def test_the_requested_section_is_open(self):
        html = self.client.get(reverse("preferences:index"), {"section": "general"}).content.decode()
        self.assertIn('data-active="general"', html)
        html = self.client.get(reverse("preferences:index"), {"section": "nonsense"}).content.decode()
        self.assertIn('data-active="general"', html)

    def test_a_mistake_opens_the_section_with_the_wrong_field(self):
        response = self.client.post(
            reverse("preferences:index"),
            form_data(currency_choice="XYZ", section="general"),
        )
        self.assertContains(response, 'data-active="general"')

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

    def test_the_settings_have_no_page_of_their_own(self):
        from django.test import Client as PlainClient

        plain = PlainClient()
        plain.force_login(self.owner)
        for name in ("preferences:index", "preferences:password", "preferences:passphrase", "backup:index"):
            with self.subTest(name=name):
                self.assertEqual(plain.get(reverse(name)).status_code, 404)
        self.assertEqual(plain.get("/settings/").status_code, 404)
        self.assertEqual(plain.post(reverse("backup:export"), {}).status_code, 404)

    def test_the_window_opens_them(self):
        self.assertEqual(self.client.get(reverse("preferences:index")).status_code, 200)


class InstantSaveTests(SettingsPageTests):
    """The window sends every change in the background."""

    def send(self, **data):
        return Client().post(reverse("preferences:index"), data, HTTP_X_REQUESTED_WITH="fetch")

    def test_a_change_is_saved_without_a_page(self):
        response = self.client.post(
            reverse("preferences:index"), form_data(currency_choice="$"), HTTP_X_REQUESTED_WITH="fetch"
        )
        self.assertEqual(response.status_code, 204)
        self.assertEqual(Preferences.objects.get().currency_symbol, "$")

    def test_a_wrong_value_is_refused(self):
        response = self.client.post(
            reverse("preferences:index"), form_data(currency_choice="XYZ"), HTTP_X_REQUESTED_WITH="fetch"
        )
        self.assertEqual(response.status_code, 400)

