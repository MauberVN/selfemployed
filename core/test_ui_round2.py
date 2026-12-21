"""Interface corrections: messages in the corner, requirement lists, lists without edit buttons,
empty order lines marked red, the unsaved-changes guard and the styled drop-downs in the markup."""

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import Client as PlainClient
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from catalog.models import Service
from clients.models import Client
from orders.services import OrderItemData, create_order

User = get_user_model()
PASSWORD = "river-stone-2026"


class LoggedIn(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("owner", password=PASSWORD)
        self.client.force_login(self.owner)
        self.service = Service.objects.create(
            name="Логотип", price=Decimal("100"), estimated_duration=timedelta(hours=1)
        )
        self.ivan = Client.objects.create(phone="+375291234567", name="Иван")


class ToastTests(LoggedIn):
    def test_a_message_floats_in_the_corner_with_its_text(self):
        response = self.client.post(
            reverse("clients:edit", args=[self.ivan.pk]), {"phone": "+375291234567", "name": "Иван"}, follow=True
        )
        html = response.content.decode()
        self.assertIn('class="toast-stack" data-toasts', html)
        self.assertIn("Изменения клиента сохранены.", html)
        self.assertIn('data-toast="success"', html)

    def test_the_messages_of_saving_name_what_was_saved(self):
        response = self.client.post(
            reverse("catalog:edit", args=[self.service.pk]),
            {"name": "Логотип", "price": "100", "days": 0, "hours": 1, "minutes": 0,
             "is_active": "on"},
            follow=True,
        )
        self.assertContains(response, "Изменения услуги сохранены.")
        response = self.client.post(
            reverse("clients:create"), {"phone": "+375291112233", "name": "Пётр"}, follow=True
        )
        self.assertContains(response, "Клиент добавлен.")
        self.assertNotContains(response, "Клиент добавлен:")

    def test_the_scripts_of_the_page_frame_are_loaded(self):
        html = self.client.get(reverse("orders:index")).content.decode()
        for name in ("select.js", "toasts.js", "unsaved-guard.js", "reveal-secret.js"):
            self.assertIn(f"js/{name}", html)
        self.assertIn('id="leave-dialog"', html)
        self.assertIn("Выйти без сохранения?", html)


class PasswordRulesTests(TestCase):
    def test_the_check_of_common_passwords(self):
        User.objects.create_user("owner", password=PASSWORD)
        url = reverse("accounts:password_rules")
        self.assertEqual(self.client.post(url, {"password": "password"}).json(), {"common": True})
        self.assertEqual(self.client.post(url, {"password": "copper-lake-4417"}).json(), {"common": False})
        self.assertEqual(self.client.get(url).status_code, 405)

    def test_it_is_available_without_login_and_before_the_first_setup(self):
        url = reverse("accounts:password_rules")
        self.assertEqual(self.client.post(url, {"password": "x"}).status_code, 200)  # no owner yet
        User.objects.create_user("owner", password=PASSWORD)
        self.assertEqual(PlainClient().post(url, {"password": "x"}).status_code, 200)  # logged out

    def test_the_pages_that_ask_for_a_password_show_the_list(self):
        html = self.client.get(reverse("accounts:setup")).content.decode()
        self.assertIn('data-rules="password"', html)
        for text in ("Не короче 8 символов", "Не только цифры", "Не из списка распространённых паролей"):
            self.assertIn(text, html)
        self.assertNotIn("Не короче 8 символов, не только цифры", html)
        self.assertIn("js/password-rules.js", html)

    def test_the_login_page_has_the_link_under_the_password(self):
        User.objects.create_user("owner", password=PASSWORD)
        html = self.client.get(reverse("accounts:login")).content.decode()
        self.assertIn('class="auth-card"', html)
        self.assertLess(html.index('name="password"'), html.index(reverse("accounts:forgot")))
        self.assertLess(html.index(reverse("accounts:forgot")), html.index("Войти</button>"))

    def test_the_wording_of_the_recovery_page(self):
        from accounts import passphrase

        User.objects.create_user("owner", password=PASSWORD)
        passphrase.set_passphrase("тихая река медленно течёт")
        html = self.client.get(reverse("accounts:forgot")).content.decode()
        self.assertIn(">Сохранить<", html)
        self.assertIn(">Вернуться<", html)
        self.assertNotIn("Сменить пароль и войти", html)
        self.assertNotIn("Вернуться ко входу", html)

    def test_the_forced_page_is_not_a_page_for_everyone(self):
        User.objects.create_user("owner", password=PASSWORD)
        self.client.post(reverse("accounts:login"), {"password": PASSWORD})  # no phrase yet: forced
        html = self.client.get(reverse("accounts:passphrase")).content.decode()
        self.assertIn('data-rules="phrase"', html)
        self.assertNotIn("Кто знает фразу", html)
        self.assertEqual(self.client.post(reverse("accounts:password_rules"), {"password": "x"}).status_code, 200)

    def test_without_the_forcing_the_page_leads_to_the_application(self):
        owner = User.objects.create_user("owner", password=PASSWORD)
        self.client.force_login(owner)
        self.assertRedirects(
            self.client.get(reverse("accounts:passphrase")), reverse("orders:index"), fetch_redirect_response=False
        )


class ListsTests(LoggedIn):
    def test_the_lists_of_clients_and_services_have_no_edit_buttons(self):
        for name in ("clients:list", "catalog:list"):
            html = self.client.get(reverse(name)).content.decode()
            main = html.split("<main")[1].split("</main>")[0]
            self.assertNotIn("Изменить", main, name)
            self.assertNotIn("col-actions", main, name)
            self.assertIn(">Поиск<", main, name)

    def test_the_client_page_keeps_its_edit_button(self):
        html = self.client.get(reverse("clients:detail", args=[self.ivan.pk])).content.decode()
        self.assertIn("Изменить клиента", html)

    def test_the_order_list_search_is_just_search(self):
        create_order(self.ivan, [OrderItemData(self.service, 1)])
        html = self.client.get(reverse("orders:index")).content.decode()
        self.assertIn(">Поиск<", html)
        self.assertNotIn("Поиск по клиенту", html)

    def test_the_captions_above_the_fields_are_not_clickable(self):
        css = (__import__("django.conf", fromlist=["settings"]).settings.BASE_DIR / "static/css/theme.css").read_text(
            encoding="utf-8"
        )
        self.assertIn(".form-label { pointer-events: none; }", css)
        self.assertNotIn("label[for] { cursor: pointer; }", css)


class OrderPlannedTests(LoggedIn):
    def test_an_order_without_a_deadline_shows_its_day_with_2359(self):
        now = timezone.now()
        create_order(self.ivan, [OrderItemData(self.service, 1)], accepted_at=now, planned_at=now)
        html = self.client.get(reverse("orders:index")).content.decode()
        self.assertIn("23:59", html)
        self.assertNotIn("без срока", html)

    def test_the_status_of_an_overdue_order_looks_like_any_other(self):
        create_order(self.ivan, [OrderItemData(self.service, 1)], accepted_at=timezone.now() - timedelta(days=4))
        html = self.client.get(reverse("orders:index")).content.decode()
        self.assertIn("row-overdue", html)
        self.assertIn('class="status status-accepted">Принят', html)
        self.assertNotIn("status-overdue", html)


class EmptyOrderLineTests(LoggedIn):
    def post_empty_line(self, url):
        return self.client.post(
            url,
            {
                "client": self.ivan.pk,
                "items-TOTAL_FORMS": 1,
                "items-INITIAL_FORMS": 0,
                "items-0-service": "",
                "items-0-quantity": "",
            },
        )

    def test_only_empty_lines_mark_the_fields_instead_of_the_general_message(self):
        response = self.post_empty_line(reverse("orders:create"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertNotContains(response, "Добавьте в заказ хотя бы одну услугу.")
        self.assertIn("is-invalid", html)
        self.assertGreaterEqual(html.count('class="field-error"'), 2)  # the service and the quantity

    def test_an_order_without_any_lines_still_gets_the_general_message(self):
        response = self.client.post(
            reverse("orders:create"),
            {"client": self.ivan.pk, "items-TOTAL_FORMS": 0, "items-INITIAL_FORMS": 0},
        )
        self.assertContains(response, "Добавьте в заказ хотя бы одну услугу.")

    def test_editing_with_the_saved_lines_removed_and_an_empty_line_added(self):
        order = create_order(self.ivan, [OrderItemData(self.service, 1)])
        item = order.items.get()
        response = self.client.post(
            reverse("orders:edit", args=[order.pk]),
            {
                "client": self.ivan.pk,
                "items-TOTAL_FORMS": 2,
                "items-INITIAL_FORMS": 1,
                "items-0-id": item.pk,
                "items-0-service": self.service.pk,
                "items-0-quantity": 1,
                "items-0-DELETE": "on",
                "items-1-service": "",
                "items-1-quantity": "",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Добавьте в заказ хотя бы одну услугу.")
        self.assertIn("is-invalid", response.content.decode())
        self.assertEqual(order.items.count(), 1)  # nothing was saved


class GuardMarkupTests(LoggedIn):
    def test_the_edit_forms_are_guarded(self):
        order = create_order(self.ivan, [OrderItemData(self.service, 1)])
        for url in (
            reverse("orders:create"),
            reverse("orders:edit", args=[order.pk]),
            reverse("clients:create"),
            reverse("clients:edit", args=[self.ivan.pk]),
            reverse("catalog:create"),
            reverse("catalog:edit", args=[self.service.pk]),
        ):
            self.assertIn("data-guard", self.client.get(url).content.decode(), url)

    def test_the_settings_forms_are_guarded(self):
        html = self.client.get(reverse("preferences:index")).content.decode()
        self.assertGreaterEqual(html.count("data-guard"), 3)  # the settings, the password, the phrase

    def test_the_filter_forms_are_not_guarded(self):
        self.assertNotIn("data-guard", self.client.get(reverse("orders:index")).content.decode())


class StylesTests(TestCase):
    """The styles of the new parts are in the style sheet (they were lost once by a bad edit)."""

    def test_the_new_parts_have_their_styles(self):
        from django.conf import settings

        css = (settings.BASE_DIR / "static/css/app.css").read_text(encoding="utf-8")
        for selector in (
            ".toast-stack", ".toast-item", ".sel-list", ".sel-option", ".sel-button", ".leave-dialog",
            ".reveal-button", ".req-list", ".req.is-met", ".req.is-unmet", ".auth-card", ".field-row",
            ".settings-window", "body.is-embedded .settings-content", ".nav-tools .nav-link",
        ):
            self.assertIn(selector, css, selector)
