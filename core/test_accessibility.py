"""Checks of the accessibility and layout fixes made after the interface review."""

from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from catalog.models import Service
from clients.models import Client
from orders.services import OrderItemData, create_order

User = get_user_model()
NBSP = "\u00a0"


class LoggedIn(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("owner", password="river-stone-2026")
        self.client.force_login(self.owner)


class NavigationTests(LoggedIn):
    def test_main_is_focusable_for_the_skip_link(self):
        html = self.client.get(reverse("clients:list")).content.decode()
        self.assertIn('href="#content"', html)
        self.assertIn('<main id="content" class="container-app py-4" tabindex="-1">', html)

    def test_aria_current_page_only_on_the_section_page(self):
        on_list = self.client.get(reverse("clients:list")).content.decode()
        self.assertIn('href="/clients/" aria-current="page"', on_list)
        on_form = self.client.get(reverse("clients:create")).content.decode()
        self.assertIn('href="/clients/" aria-current="true"', on_form)
        self.assertNotIn('aria-current="page"', on_form)

    def test_other_sections_have_no_aria_current(self):
        html = self.client.get(reverse("catalog:list")).content.decode()
        self.assertEqual(html.count("aria-current"), 1)

    def test_no_skip_link_on_the_login_page(self):
        self.client.logout()
        html = self.client.get(reverse("accounts:login")).content.decode()
        self.assertNotIn("skip-link", html)

    def test_focus_script_is_included(self):
        self.assertContains(self.client.get(reverse("clients:list")), "js/form-focus.js")


class FieldErrorTests(LoggedIn):
    def test_single_error_is_an_alert_with_text(self):
        response = self.client.post(reverse("clients:create"), {"phone": "12345", "name": ""})
        self.assertContains(response, 'id="id_phone_error" role="alert"')
        self.assertNotContains(response, "<li>")
        self.assertContains(response, 'aria-invalid="true"')
        self.assertContains(response, "is-invalid")

    def test_several_errors_are_a_list(self):
        self.client.logout()
        User.objects.all().delete()
        response = self.client.post(
            reverse("accounts:setup"), {"password1": "12345", "password2": "12345"}
        )
        self.assertContains(response, "<ul>")
        self.assertGreaterEqual(response.content.decode().count("<li>"), 2)

    def test_existing_client_link_is_inside_the_error(self):
        existing = Client.objects.create(phone="+375291234567", name="Иван")
        response = self.client.post(reverse("clients:create"), {"phone": "+375291234567", "name": ""})
        html = response.content.decode()
        start = html.index('id="id_phone_error"')
        end = html.index("</div>", html.index("</div>", start) + 1)
        block = html[start:end]
        self.assertIn(reverse("clients:detail", args=[existing.pk]), block)
        self.assertIn("Открыть клиента «Иван»", block)
        self.assertIn('aria-describedby="id_phone_help id_phone_error"', html)

    def test_phone_placeholder_ends_with_an_ellipsis(self):
        self.assertContains(self.client.get(reverse("clients:create")), 'placeholder="+375 29 123-45-67…"')


class AuthPageTests(TestCase):
    def test_setup_has_a_hidden_username_and_a_code_element(self):
        response = self.client.get(reverse("accounts:setup"))
        self.assertContains(response, 'name="username" value="owner" autocomplete="username" class="visually-hidden"')
        self.assertContains(response, '<code translate="no">python manage.py changepassword owner</code>')
        self.assertContains(response, 'autocomplete="new-password"')
        self.assertContains(response, "autofocus")

    def test_login_uses_the_real_username_of_the_account(self):
        User.objects.create_superuser("admin", password="river-stone-2026")
        response = self.client.get(reverse("accounts:login"))
        self.assertContains(response, 'name="username" value="admin"')


class TableTests(LoggedIn):
    def test_scroll_regions_are_keyboard_reachable(self):
        client = Client.objects.create(phone="+375291234567", name="Иван")
        service = Service.objects.create(name="Логотип", price=1, estimated_duration=timedelta(hours=1))
        create_order(client, [OrderItemData(service, 1)])
        pages = [
            (reverse("clients:list"), "Список клиентов"),
            (reverse("clients:detail", args=[client.pk]), "Заказы клиента"),
            (reverse("catalog:list"), "Список услуг"),
        ]
        for url, label in pages:
            with self.subTest(url=url):
                self.assertContains(
                    self.client.get(url),
                    f'class="table-surface" tabindex="0" role="region" aria-label="{label}"',
                )

    def test_secondary_columns_are_hidden_on_narrow_screens(self):
        Client.objects.create(phone="+375291234567", name="Иван")
        Service.objects.create(name="Логотип", price=1, estimated_duration=timedelta(hours=1))
        clients = self.client.get(reverse("clients:list")).content.decode()
        self.assertIn('class="num d-none d-sm-table-cell">Заказов', clients)
        services = self.client.get(reverse("catalog:list")).content.decode()
        self.assertIn('class="num d-none d-sm-table-cell">Длительность', services)
        self.assertIn('class="d-none d-sm-table-cell">Состояние', services)

    def test_inactive_state_stays_visible_as_text_on_narrow_screens(self):
        Service.objects.create(name="Логотип", price=1, is_active=False, estimated_duration=timedelta(hours=1))
        html = self.client.get(reverse("catalog:list")).content.decode()
        self.assertIn('class="d-block d-sm-none text-muted-se small">Неактивна', html)

    def test_the_duration_is_always_shown(self):
        Service.objects.create(name="Логотип", price=1, estimated_duration=timedelta(hours=1))
        self.assertContains(self.client.get(reverse("catalog:list")), f"1{NBSP}ч")

    def test_nameless_client_shows_a_formatted_phone_everywhere(self):
        client = Client.objects.create(phone="+375331000000")
        formatted = f"+375{NBSP}33{NBSP}100-00-00"
        self.assertContains(self.client.get(reverse("clients:list")), f">{formatted}</a>")
        detail = self.client.get(reverse("clients:detail", args=[client.pk]))
        self.assertContains(detail, f"<title>{formatted} —")
        self.assertContains(detail, f'<h1 class="h3 mb-0">{formatted}</h1>')
        delete = self.client.get(reverse("clients:delete", args=[client.pk]))
        self.assertContains(delete, f"«{formatted}»")

    def test_dates_use_time_elements(self):
        client = Client.objects.create(phone="+375291234567", name="Иван")
        service = Service.objects.create(name="Логотип", price=1, estimated_duration=timedelta(days=1))
        create_order(client, [OrderItemData(service, 1)], accepted_at=timezone.now())
        html = self.client.get(reverse("clients:detail", args=[client.pk])).content.decode()
        self.assertEqual(html.count("<time datetime="), 2)

    def test_names_are_links_with_wrapping_rules(self):
        css = open("static/css/app.css", encoding="utf-8").read()
        self.assertIn("overflow-wrap: anywhere", css)
        self.assertIn("text-decoration: underline", css)


class EmptyStateTests(LoggedIn):
    def test_one_primary_button_on_an_empty_list(self):
        for url in (reverse("clients:list"), reverse("catalog:list")):
            with self.subTest(url=url):
                html = self.client.get(url).content.decode()
                self.assertEqual(html.count("btn btn-primary"), 1)

    def test_header_button_returns_when_there_is_data(self):
        Client.objects.create(phone="+375291234567")
        html = self.client.get(reverse("clients:list")).content.decode()
        self.assertEqual(html.count("btn btn-primary"), 1)
        self.assertIn("Добавить клиента", html)


class PaginationTests(LoggedIn):
    def test_labels_rel_and_current_page(self):
        Client.objects.bulk_create([Client(phone=f"+3752900{i:05d}") for i in range(40)])
        first = self.client.get(reverse("clients:list")).content.decode()
        self.assertIn('rel="next" aria-label="Следующая страница"', first)
        self.assertIn('<span class="page-link" aria-current="page">Страница 1 из 2</span>', first)
        self.assertNotIn('rel="prev"', first)
        second = self.client.get(reverse("clients:list"), {"page": 2}).content.decode()
        self.assertIn('rel="prev" aria-label="Предыдущая страница"', second)


class ServiceFormTests(LoggedIn):
    def test_price_has_a_currency_suffix(self):
        html = self.client.get(reverse("catalog:create")).content.decode()
        self.assertIn('<span class="input-group-text">Br</span>', html)

    def test_duration_group_is_described_and_inputs_do_not_autocomplete(self):
        html = self.client.get(reverse("catalog:create")).content.decode()
        self.assertIn('<fieldset class="mb-3" aria-describedby="duration-help">', html)
        self.assertIn('id="duration-help"', html)
        self.assertEqual(html.count('inputmode="numeric" autocomplete="off"') + html.count('autocomplete="off" inputmode="numeric"'), 3)
        self.assertNotIn("text-secondary small", html)


class ServiceDeleteTests(LoggedIn):
    def setUp(self):
        super().setUp()
        self.service = Service.objects.create(name="Сайт", price=Decimal("10"), estimated_duration=timedelta(hours=1))

    def used(self):
        create_order(Client.objects.create(phone="+375291234567"), [OrderItemData(self.service, 1)])

    def test_unused_service_has_a_danger_alert_and_cancel_first(self):
        html = self.client.get(reverse("catalog:delete", args=[self.service.pk])).content.decode()
        self.assertIn("alert alert-danger", html)
        self.assertLess(html.index("Отмена"), html.index("Удалить услугу</button>"))
        self.assertNotIn("Назад", html)

    def test_used_service_message_has_no_declension(self):
        self.used()
        for n_extra in (0,):
            html = self.client.get(reverse("catalog:delete", args=[self.service.pk])).content.decode()
            self.assertIn("Позиций заказов с этой услугой: 1.", html)
            self.assertLess(html.index("Отмена"), html.index("Сделать неактивной</button>"))

    def test_inactive_used_service_has_text_instead_of_a_disabled_button(self):
        self.used()
        self.service.is_active = False
        self.service.save()
        html = self.client.get(reverse("catalog:delete", args=[self.service.pk])).content.decode()
        self.assertIn("Услуга уже неактивна.", html)
        self.assertNotIn("disabled", html)
        self.assertNotIn("Назад", html)


class ClientDetailTests(LoggedIn):
    def test_delete_is_separated_from_the_primary_action(self):
        client = Client.objects.create(phone="+375291234567", name="Иван")
        html = self.client.get(reverse("clients:detail", args=[client.pk])).content.decode()
        # the delete button stands alone: no heading and no rule above it
        self.assertNotIn("Другие действия", html)
        self.assertNotIn("<hr", html)
        self.assertLess(html.index("Изменить клиента"), html.index("Удалить клиента"))
        main = html.split("<main")[1].split("</main>")[0]  # not the windows of the page frame
        self.assertEqual(main.count("btn btn-danger"), 1)


class PassphrasePageTests(TestCase):
    """Markup of the pages of the code phrase (stage 6, part 2)."""

    PHRASE = "тихая река медленно течёт"

    def to_step_two(self):
        self.client.post(
            reverse("accounts:setup"), {"password1": "river-stone-2026", "password2": "river-stone-2026"}
        )
        return self.client.get(reverse("accounts:setup_passphrase")).content.decode()

    def test_step_two_fields(self):
        html = self.to_step_two()
        # typed blind and never saved by a password manager: not "new-password", no spell check
        self.assertEqual(html.count('autocomplete="off"'), 2)
        self.assertEqual(html.count('spellcheck="false"'), 2)
        self.assertNotIn("data-reveal", html)  # the eye is added to every password field by the script
        self.assertIn('data-label-show="Показать"', html)
        self.assertNotIn('autocomplete="new-password"', html)
        self.assertEqual(html.count("autofocus"), 1)
        self.assertIn('for="id_phrase1"', html)
        self.assertNotIn("id_phrase1_help", html)  # the hint is the list of requirements now
        self.assertIn('data-rules="phrase"', html)
        self.assertIn("js/reveal-secret.js", html)
        self.assertNotIn("skip-link", html)

    def test_step_two_errors_are_text_alerts(self):
        self.to_step_two()
        response = self.client.post(reverse("accounts:setup_passphrase"), {"phrase1": "да да", "phrase2": "да да"})
        self.assertContains(response, 'id="id_phrase1_error" role="alert"')
        self.assertContains(response, 'aria-invalid="true"')
        self.assertContains(response, "<li>", count=2)  # two problems (words and length), listed

    def test_recovery_page(self):
        User.objects.create_user("owner", password="river-stone-2026")
        from accounts import passphrase

        passphrase.set_passphrase(self.PHRASE)
        html = self.client.get(reverse("accounts:forgot")).content.decode()
        self.assertEqual(html.count("autofocus"), 1)
        self.assertIn('name="phrase"', html)
        self.assertIn('autocomplete="new-password"', html)
        self.assertIn("js/reveal-secret.js", html)
        self.assertIn(reverse("accounts:login"), html)

    def test_a_pause_is_announced_as_an_alert(self):
        User.objects.create_user("owner", password="river-stone-2026")
        for _attempt in range(5):
            self.client.post(reverse("accounts:login"), {"password": "wrong"})
        response = self.client.post(reverse("accounts:login"), {"password": "wrong"})
        self.assertContains(response, 'role="alert">Слишком много неудачных попыток', status_code=429)

    def test_the_reveal_button_script_is_progressive(self):
        source = (settings.BASE_DIR / "static" / "js" / "reveal-secret.js").read_text(encoding="utf-8")
        self.assertIn('button.type = "button"', source)  # never submits the form
        self.assertIn("labelShow", source)  # the labels come from the (translated) page
        self.assertIn('aria-label', source)  # an icon button has a name
        self.assertIn('"eye"', source)
        self.assertNotIn("http", source)  # nothing from the internet
