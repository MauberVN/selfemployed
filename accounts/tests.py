from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import passphrase
from .owner import OWNER_USERNAME

User = get_user_model()
GOOD_PASSWORD = "river-stone-2026"
GOOD_PHRASE = "тихая река медленно течёт"


class FirstRunTests(TestCase):
    def test_any_page_leads_to_setup_when_there_is_no_user(self):
        for url in ("/", reverse("clients:list"), reverse("catalog:list"), reverse("accounts:login")):
            with self.subTest(url=url):
                self.assertRedirects(self.client.get(url), reverse("accounts:setup"), fetch_redirect_response=False)

    def test_setup_page_is_shown(self):
        response = self.client.get(reverse("accounts:setup"))
        self.assertContains(response, "Задайте пароль")

    def test_setup_creates_owner_and_logs_in(self):
        """Two steps: the password, then the code phrase; the account appears after step 2."""
        response = self.client.post(
            reverse("accounts:setup"), {"password1": GOOD_PASSWORD, "password2": GOOD_PASSWORD}
        )
        self.assertRedirects(response, reverse("accounts:setup_passphrase"), fetch_redirect_response=False)
        self.assertFalse(User.objects.exists())
        response = self.client.post(
            reverse("accounts:setup_passphrase"), {"phrase1": GOOD_PHRASE, "phrase2": GOOD_PHRASE}
        )
        self.assertRedirects(response, reverse("orders:index"), fetch_redirect_response=False)
        owner = User.objects.get()
        self.assertEqual(owner.username, OWNER_USERNAME)
        self.assertTrue(owner.check_password(GOOD_PASSWORD))
        self.assertNotEqual(owner.password, GOOD_PASSWORD)  # stored hashed
        self.assertTrue(passphrase.verify(GOOD_PHRASE))
        self.assertEqual(self.client.get(reverse("clients:list")).status_code, 200)

    def test_setup_rejects_different_passwords(self):
        response = self.client.post(
            reverse("accounts:setup"), {"password1": GOOD_PASSWORD, "password2": "other-password-1"}
        )
        self.assertContains(response, "Пароли не совпадают.")
        self.assertFalse(User.objects.exists())

    def test_setup_rejects_weak_passwords(self):
        for weak in ("short1", "12345678", "password"):
            with self.subTest(password=weak):
                response = self.client.post(
                    reverse("accounts:setup"), {"password1": weak, "password2": weak}
                )
                self.assertEqual(response.status_code, 200)
                self.assertFalse(User.objects.exists())

    def test_setup_is_closed_after_the_first_launch(self):
        User.objects.create_user(OWNER_USERNAME, password=GOOD_PASSWORD)
        response = self.client.post(
            reverse("accounts:setup"), {"password1": "new-password-77", "password2": "new-password-77"}
        )
        self.assertRedirects(response, reverse("accounts:login"), fetch_redirect_response=False)
        self.assertTrue(User.objects.get().check_password(GOOD_PASSWORD))


class LoginTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(OWNER_USERNAME, password=GOOD_PASSWORD)
        passphrase.set_passphrase(GOOD_PHRASE)  # without a phrase the login leads to its page

    def test_pages_require_login_and_remember_the_target(self):
        response = self.client.get(reverse("clients:list"))
        self.assertRedirects(
            response, f"{reverse('accounts:login')}?next=/clients/", fetch_redirect_response=False
        )

    def test_login_form_asks_only_for_a_password(self):
        response = self.client.get(reverse("accounts:login"))
        self.assertContains(response, 'name="password"')
        self.assertContains(response, 'autocomplete="current-password"')
        # the username is not asked: it is a visually hidden field for password managers
        self.assertContains(response, 'name="username" value="owner" autocomplete="username" class="visually-hidden"')
        self.assertNotContains(response, 'type="hidden" name="username"')

    def test_wrong_password(self):
        response = self.client.post(reverse("accounts:login"), {"password": "wrong-password"})
        self.assertContains(response, "Неверный пароль")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_goes_to_the_requested_page(self):
        response = self.client.post(
            reverse("accounts:login"), {"password": GOOD_PASSWORD, "next": "/clients/"}
        )
        self.assertRedirects(response, "/clients/", fetch_redirect_response=False)

    def test_login_ignores_foreign_redirect_targets(self):
        response = self.client.post(
            reverse("accounts:login"), {"password": GOOD_PASSWORD, "next": "https://evil.example/"}
        )
        self.assertRedirects(response, reverse("orders:index"), fetch_redirect_response=False)

    def test_login_works_for_an_existing_account_with_another_username(self):
        self.owner.delete()
        User.objects.create_superuser("admin", password=GOOD_PASSWORD)
        response = self.client.post(reverse("accounts:login"), {"password": GOOD_PASSWORD})
        self.assertRedirects(response, reverse("orders:index"), fetch_redirect_response=False)

    def test_logout_requires_post(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)
        self.assertEqual(self.client.get(reverse("clients:list")).status_code, 200)

    def test_logout(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(response, reverse("accounts:login"), fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse("clients:list")).status_code, 302)

    def test_pages_are_not_cached(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse("clients:list"))
        self.assertIn("no-store", response["Cache-Control"])

    def test_post_without_csrf_token_is_rejected(self):
        from django.test import Client as TestClient

        strict = TestClient(enforce_csrf_checks=True)
        strict.force_login(self.owner)
        response = strict.post(reverse("accounts:logout"))
        self.assertEqual(response.status_code, 403)


class AutoLogoutTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(OWNER_USERNAME, password=GOOD_PASSWORD)
        self.client.force_login(self.owner)

    def test_session_lasts_thirty_minutes_and_is_renewed(self):
        from django.conf import settings

        self.assertEqual(settings.SESSION_COOKIE_AGE, 30 * 60)
        self.assertTrue(settings.SESSION_SAVE_EVERY_REQUEST)

    def test_activity_extends_the_session(self):
        Session.objects.update(expire_date=timezone.now() + timedelta(minutes=1))
        self.client.get(reverse("clients:list"))
        expire = Session.objects.get().expire_date
        self.assertGreater(expire, timezone.now() + timedelta(minutes=29))

    def test_expired_session_requires_login_again(self):
        Session.objects.update(expire_date=timezone.now() - timedelta(minutes=1))
        response = self.client.get(reverse("clients:list"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response["Location"])
