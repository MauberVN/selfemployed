"""`manage.py changepassword` for the single owner, and the guards around it."""

import io
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command, get_commands
from django.test import TestCase
from django.urls import reverse

from . import passphrase, throttle
from .models import AttemptCounter
from .owner import OWNER_USERNAME

User = get_user_model()
PASSWORD = "river-stone-2026"
NEW_PASSWORD = "copper-lake-4417"
PHRASE = "тихая река медленно течёт"


def run(*args, passwords=(NEW_PASSWORD, NEW_PASSWORD)):
    out = io.StringIO()
    with mock.patch("getpass.getpass", side_effect=list(passwords)):
        call_command("changepassword", *args, stdout=out, stderr=io.StringIO())
    return out.getvalue()


class ChangePasswordCommandTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(OWNER_USERNAME, password=PASSWORD)
        passphrase.set_passphrase(PHRASE)
        for channel in (throttle.LOGIN, throttle.RECOVERY):
            for _attempt in range(6):
                with self.assertRaises((throttle.Wrong, throttle.Locked)):
                    throttle.attempt(channel, lambda: False)

    def test_this_command_is_the_one_that_runs(self):
        """It must be found before Django's own: "accounts" is listed before "django.contrib.auth"."""
        self.assertEqual(get_commands()["changepassword"], "accounts")

    def test_the_user_name_is_optional(self):
        output = run()
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password(NEW_PASSWORD))
        self.assertIn("Password changed successfully for user 'owner'", output)

    def test_the_user_name_can_still_be_given(self):
        run(OWNER_USERNAME)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password(NEW_PASSWORD))

    def test_the_account_of_another_name_is_found_without_the_name(self):
        self.owner.delete()
        User.objects.create_superuser("admin", password=PASSWORD)
        run()
        self.assertTrue(User.objects.get().check_password(NEW_PASSWORD))

    def test_the_code_phrase_is_deleted(self):
        output = run()
        self.assertFalse(passphrase.has_passphrase())
        self.assertFalse(passphrase.verify(PHRASE))
        self.assertIn("code phrase was deleted", output)

    def test_the_pauses_are_reset(self):
        self.assertGreater(throttle.seconds_left(throttle.LOGIN), 0)
        run()
        for channel in (throttle.LOGIN, throttle.RECOVERY):
            self.assertEqual(throttle.seconds_left(channel), 0)
            self.assertEqual(AttemptCounter.objects.get(channel=channel).attempts, 0)

    def test_a_failed_change_touches_nothing(self):
        with self.assertRaises(CommandError):
            run(passwords=("123", "123", "123", "123", "123", "123"))  # three weak tries in a row
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password(PASSWORD))
        self.assertTrue(passphrase.verify(PHRASE))
        self.assertGreater(throttle.seconds_left(throttle.LOGIN), 0)

    def test_an_unknown_user_touches_nothing(self):
        with self.assertRaises(CommandError):
            run("nobody")
        self.assertTrue(passphrase.verify(PHRASE))

    def test_old_sessions_end(self):
        self.client.force_login(self.owner)
        run()
        self.assertEqual(self.client.get(reverse("clients:list")).status_code, 302)

    def test_next_login_asks_for_a_new_phrase(self):
        run()
        response = self.client.post(reverse("accounts:login"), {"password": NEW_PASSWORD})
        self.assertRedirects(response, reverse("preferences:passphrase"), fetch_redirect_response=False)
        response = self.client.post(
            reverse("preferences:passphrase"),
            {"phrase1": "медный чайник на столе", "phrase2": "медный чайник на столе"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(passphrase.verify("медный чайник на столе"))
        self.assertFalse(passphrase.verify(PHRASE))

    def test_a_locked_out_owner_gets_in_after_the_command(self):
        self.assertEqual(
            self.client.post(reverse("accounts:login"), {"password": PASSWORD}).status_code, 429
        )
        run()
        response = self.client.post(reverse("accounts:login"), {"password": NEW_PASSWORD})
        self.assertEqual(response.status_code, 302)
