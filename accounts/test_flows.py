"""The code phrase and the limits on guessing, as the owner meets them (stage 6, part 2)."""

from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.test import Client, TestCase
from django.urls import reverse

from . import passphrase, throttle
from .models import AttemptCounter
from .owner import OWNER_USERNAME
from .passphrase import PENDING_KEY
from .test_throttle import Clock
from .throttle import LOGIN, RECOVERY

User = get_user_model()
PASSWORD = "river-stone-2026"
NEW_PASSWORD = "copper-lake-4417"
PHRASE = "тихая река медленно течёт"
NEW_PHRASE = "медный чайник на столе"
SETUP = reverse("accounts:setup")
SETUP2 = reverse("accounts:setup_passphrase")
LOGIN_URL = reverse("accounts:login")
FORGOT = reverse("accounts:forgot")
PHRASE_URL = reverse("accounts:passphrase")  # the phrase that the login demands
SETTINGS_PHRASE_URL = reverse("preferences:passphrase")  # changing it, in the settings window
SETTINGS_LOGIN = reverse("preferences:index") + "?section=login"


def attempts(channel=LOGIN):
    row = AttemptCounter.objects.filter(channel=channel).first()
    return row.attempts if row else 0


class TimeMixin:
    def freeze_time(self):
        self.clock = Clock()
        patcher = mock.patch("accounts.throttle._now", self.clock)
        patcher.start()
        self.addCleanup(patcher.stop)


# ---------------------------------------------------------------- first launch: two steps


class WizardTests(TestCase):
    def step1(self, password=PASSWORD, repeat=None):
        return self.client.post(SETUP, {"password1": password, "password2": repeat or password})

    def step2(self, phrase=PHRASE, repeat=None):
        return self.client.post(SETUP2, {"phrase1": phrase, "phrase2": repeat or phrase})

    def test_step_one_only_remembers_the_hash_and_creates_nothing(self):
        response = self.step1()
        self.assertRedirects(response, SETUP2, fetch_redirect_response=False)
        self.assertFalse(User.objects.exists())
        self.assertFalse(passphrase.has_passphrase())
        stored = self.client.session["setup_password"]["hash"]
        self.assertTrue(stored.startswith("pbkdf2_sha256$"))
        self.assertNotIn(PASSWORD, str(dict(self.client.session)))

    def test_step_one_texts(self):
        html = self.client.get(SETUP).content.decode()
        self.assertIn("Задайте пароль для дальнейшего входа в систему", html)
        self.assertIn(">Сохранить</button>", html)

    def test_weak_password_stays_on_step_one(self):
        response = self.step1("12345678")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("setup_password", self.client.session)

    def test_step_two_without_step_one_leads_back(self):
        self.assertRedirects(self.client.get(SETUP2), SETUP, fetch_redirect_response=False)
        self.assertRedirects(self.step2(), SETUP, fetch_redirect_response=False)
        self.assertFalse(User.objects.exists())

    def test_step_two_page(self):
        self.step1()
        html = self.client.get(SETUP2).content.decode()
        self.assertIn("Придумайте кодовую фразу", html)
        self.assertIn("Теперь задайте кодовую фразу", html)
        self.assertIn(">Вернуться</a>", html)
        self.assertIn(reverse("accounts:setup"), html)  # the way back

    def test_the_account_appears_only_after_step_two(self):
        self.step1()
        response = self.step2()
        self.assertRedirects(response, reverse("orders:index"), fetch_redirect_response=False)
        owner = User.objects.get()
        self.assertEqual(owner.username, OWNER_USERNAME)
        self.assertTrue(owner.is_staff and owner.is_superuser)
        self.assertTrue(owner.check_password(PASSWORD))
        self.assertTrue(passphrase.verify(PHRASE))
        self.assertNotIn("setup_password", self.client.session)
        self.assertNotIn(PENDING_KEY, self.client.session)
        self.assertEqual(self.client.get(reverse("clients:list")).status_code, 200)

    def test_the_welcome_message_is_shown(self):
        self.step1()
        response = self.step2()
        page = self.client.get(response["Location"])
        self.assertContains(page, "Пароль и кодовая фраза заданы")

    def test_bad_phrases_keep_the_wizard_open(self):
        self.step1()
        cases = {
            "too short": ("я бы не", None),
            "one long word": ("очень-длинная-фраза-без-пробелов", None),
            "different": (PHRASE, NEW_PHRASE),
            "repeated words": ("да да да да да да да да", None),
        }
        for name, (phrase, repeat) in cases.items():
            with self.subTest(name):
                response = self.step2(phrase, repeat)
                self.assertEqual(response.status_code, 200)
                self.assertFalse(User.objects.exists())
                self.assertIn("setup_password", self.client.session)

    def test_the_phrase_must_not_equal_the_password(self):
        self.step1("silver lake morning 2026")
        response = self.step2("Silver Lake Morning 2026")
        self.assertContains(response, "Кодовая фраза не должна совпадать с паролем")
        self.assertFalse(User.objects.exists())

    def test_the_phrase_is_never_sent_back_in_the_page(self):
        self.step1()
        response = self.step2("я бы не")
        self.assertNotContains(response, "я бы не")

    def test_the_wizard_expires(self):
        self.step1()
        with mock.patch("accounts.views.time") as fake_time:
            fake_time.time.return_value = self.client.session["setup_password"]["at"] + 31 * 60
            response = self.step2()
        self.assertRedirects(response, SETUP, fetch_redirect_response=False)
        self.assertFalse(User.objects.exists())
        self.assertNotIn("setup_password", self.client.session)

    def test_the_wizard_is_closed_after_the_first_launch(self):
        User.objects.create_user(OWNER_USERNAME, password=PASSWORD)
        self.assertRedirects(self.client.get(SETUP2), LOGIN_URL, fetch_redirect_response=False)
        self.assertRedirects(self.step1(), LOGIN_URL, fetch_redirect_response=False)
        self.assertTrue(User.objects.get().check_password(PASSWORD))

    def test_two_windows_cannot_create_two_accounts(self):
        self.step1()
        with mock.patch("accounts.views.owner_exists", side_effect=[False, True]):
            response = self.step2()  # another window finished the wizard in between
        self.assertRedirects(response, LOGIN_URL, fetch_redirect_response=False)
        self.assertFalse(User.objects.exists())
        self.assertFalse(passphrase.has_passphrase())

    def test_the_other_pages_lead_to_step_one_until_the_account_exists(self):
        for url in ("/", reverse("clients:list"), LOGIN_URL, FORGOT, PHRASE_URL):
            with self.subTest(url=url):
                self.assertRedirects(self.client.get(url), SETUP, fetch_redirect_response=False)
        self.assertEqual(self.client.get(SETUP).status_code, 200)
        self.step1()
        self.assertEqual(self.client.get(SETUP2).status_code, 200)

    def test_abandoning_after_step_one_leaves_no_account(self):
        self.step1()
        fresh = Client()  # the next launch: step one again
        self.assertRedirects(fresh.get("/"), SETUP, fetch_redirect_response=False)
        self.assertFalse(User.objects.exists())


# ---------------------------------------------------------------- login without a phrase


class ForcedPhraseTests(TestCase):
    """An owner from before the phrase existed (or after `changepassword`) must set one."""

    def setUp(self):
        self.owner = User.objects.create_user(OWNER_USERNAME, password=PASSWORD)

    def log_in(self, **extra):
        return self.client.post(LOGIN_URL, {"password": PASSWORD, **extra})

    def test_login_leads_to_the_phrase_page(self):
        response = self.log_in()
        self.assertRedirects(response, PHRASE_URL, fetch_redirect_response=False)
        self.assertTrue(self.client.session[PENDING_KEY])

    def test_the_requested_page_is_remembered(self):
        response = self.log_in(next="/clients/")
        self.assertEqual(response["Location"], f"{PHRASE_URL}?next=%2Fclients%2F")

    def test_every_other_page_leads_to_the_phrase_page(self):
        self.log_in()
        for url in (reverse("orders:index"), reverse("clients:list"), reverse("preferences:index"),
                    reverse("backup:index"), "/admin/", LOGIN_URL):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response["Location"].startswith(PHRASE_URL))

    def test_a_post_elsewhere_leads_to_the_page_without_next(self):
        self.log_in()
        response = self.client.post(reverse("clients:create"), {"phone": "+375291234567"})
        self.assertEqual(response["Location"], PHRASE_URL)

    def test_logout_and_static_files_stay_available(self):
        self.log_in()
        self.assertEqual(self.client.post(reverse("accounts:logout")).status_code, 302)
        self.assertNotIn(PENDING_KEY, self.client.session)

    def test_the_page_has_no_navigation_and_no_password_field(self):
        self.log_in()
        html = self.client.get(PHRASE_URL).content.decode()
        self.assertIn("Задайте кодовую фразу", html)
        self.assertNotIn("Основная навигация", html)
        self.assertNotIn("current_password", html)  # the password was typed a moment ago
        self.assertIn("Выйти без кодовой фразы", html)
        self.assertNotIn("К настройкам", html)

    def test_setting_the_phrase_unlocks_the_site(self):
        self.log_in(next="/clients/")
        response = self.client.post(
            PHRASE_URL, {"phrase1": PHRASE, "phrase2": PHRASE, "next": "/clients/"}
        )
        self.assertRedirects(response, "/clients/", fetch_redirect_response=False)
        self.assertTrue(passphrase.verify(PHRASE))
        self.assertNotIn(PENDING_KEY, self.client.session)
        self.assertEqual(self.client.get(reverse("clients:list")).status_code, 200)

    def test_a_foreign_next_is_ignored(self):
        self.log_in()
        response = self.client.post(
            PHRASE_URL, {"phrase1": PHRASE, "phrase2": PHRASE, "next": "https://evil.example/"}
        )
        self.assertRedirects(response, reverse("orders:index"), fetch_redirect_response=False)

    def test_a_bad_phrase_keeps_the_site_locked(self):
        self.log_in()
        for phrase, repeat in (("я бы не", "я бы не"), (PHRASE, NEW_PHRASE)):
            response = self.client.post(PHRASE_URL, {"phrase1": phrase, "phrase2": repeat})
            self.assertEqual(response.status_code, 200)
        self.assertFalse(passphrase.has_passphrase())
        self.assertTrue(self.client.session[PENDING_KEY])
        self.assertEqual(self.client.get(reverse("clients:list")).status_code, 302)

    def test_the_phrase_must_not_equal_the_password_here_too(self):
        self.owner.set_password("silver lake morning 2026")
        self.owner.save()
        self.client.post(LOGIN_URL, {"password": "silver lake morning 2026"})
        response = self.client.post(
            PHRASE_URL, {"phrase1": "Silver Lake Morning 2026", "phrase2": "Silver Lake Morning 2026"}
        )
        self.assertContains(response, "не должна совпадать с паролем")
        self.assertFalse(passphrase.has_passphrase())

    def test_a_session_made_without_the_login_page_is_not_forced(self):
        """Sessions that already exist (and `force_login` in other tests) are not interrupted."""
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse("clients:list")).status_code, 200)

    def test_a_login_with_a_phrase_goes_straight_in(self):
        passphrase.set_passphrase(PHRASE)
        response = self.log_in(next="/clients/")
        self.assertRedirects(response, "/clients/", fetch_redirect_response=False)
        self.assertNotIn(PENDING_KEY, self.client.session)

    def test_anonymous_visitors_never_see_the_phrase_page(self):
        response = self.client.get(PHRASE_URL)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith(LOGIN_URL))


# ---------------------------------------------------------------- change of the phrase


class ChangePhraseTests(TimeMixin, TestCase):
    def setUp(self):
        self.freeze_time()
        self.owner = User.objects.create_user(OWNER_USERNAME, password=PASSWORD)
        passphrase.set_passphrase(PHRASE)
        self.client.force_login(self.owner)

    def post(self, current=PASSWORD, phrase=NEW_PHRASE, repeat=None):
        return self.client.post(
            SETTINGS_PHRASE_URL,
            {
                "phrase-current_password": current,
                "phrase-phrase1": phrase,
                "phrase-phrase2": repeat or phrase,
            },
        )

    def test_the_form_is_in_the_settings_and_asks_for_the_current_password(self):
        html = self.client.get(reverse("preferences:index")).content.decode()
        self.assertIn("Сменить кодовую фразу", html)
        self.assertIn('name="phrase-current_password"', html)
        self.assertNotIn("Кто знает фразу", html)
        self.assertNotIn("Кодовая фраза возвращает доступ", html)

    def test_the_old_page_of_the_phrase_is_only_a_way_back_to_the_settings(self):
        response = self.client.get(SETTINGS_PHRASE_URL)
        self.assertRedirects(response, SETTINGS_LOGIN, fetch_redirect_response=False)

    def test_the_phrase_is_changed(self):
        response = self.post()
        self.assertRedirects(response, SETTINGS_LOGIN, fetch_redirect_response=False)
        self.assertTrue(passphrase.verify(NEW_PHRASE))
        self.assertFalse(passphrase.verify(PHRASE))
        self.assertEqual(attempts(), 0)  # a right password resets the counter

    def test_a_wrong_password_changes_nothing_and_counts(self):
        response = self.post(current="wrong-password")
        self.assertContains(response, "Текущий пароль указан неверно")
        self.assertTrue(passphrase.verify(PHRASE))
        self.assertEqual(attempts(), 1)

    def test_problems_with_the_phrase_cost_no_attempt(self):
        self.post(phrase="я бы не")
        self.post(phrase=NEW_PHRASE, repeat=PHRASE)
        self.assertEqual(attempts(), 0)
        self.assertTrue(passphrase.verify(PHRASE))

    def test_the_new_phrase_must_not_equal_the_password(self):
        self.owner.set_password("silver lake morning 2026")
        self.owner.save()
        self.client.force_login(self.owner)
        response = self.post(current="silver lake morning 2026", phrase="SILVER lake morning 2026")
        self.assertContains(response, "не должна совпадать с паролем")
        self.assertTrue(passphrase.verify(PHRASE))

    def test_guessing_the_password_here_is_limited_like_at_login(self):
        for _attempt in range(5):
            self.post(current="wrong-password")
        response = self.post(current=PASSWORD)  # the right password is refused during the pause
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response["Retry-After"], "30")
        self.assertContains(response, "Слишком много неудачных попыток", status_code=429)
        self.assertTrue(passphrase.verify(PHRASE))
        self.clock.advance(seconds=31)
        self.assertEqual(self.post(current=PASSWORD).status_code, 302)
        self.assertTrue(passphrase.verify(NEW_PHRASE))

    def test_the_settings_page_shows_the_state_of_the_phrase(self):
        html = self.client.get(reverse("preferences:index")).content.decode()
        self.assertIn("Сменить кодовую фразу", html)
        self.assertIn("Задана", html)
        passphrase.clear_passphrase()
        html = self.client.get(reverse("preferences:index")).content.decode()
        self.assertIn("Задать кодовую фразу", html)
        self.assertIn("Не задана", html)

    def test_setting_a_first_phrase_from_the_settings(self):
        passphrase.clear_passphrase()
        self.assertEqual(self.post().status_code, 302)
        self.assertTrue(passphrase.verify(NEW_PHRASE))

    def test_the_form_cannot_be_used_without_the_password(self):
        response = self.client.post(
            SETTINGS_PHRASE_URL, {"phrase-phrase1": NEW_PHRASE, "phrase-phrase2": NEW_PHRASE}
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(passphrase.verify(PHRASE))


# ---------------------------------------------------------------- "Forgot password?"


class RecoveryTests(TimeMixin, TestCase):
    def setUp(self):
        self.freeze_time()
        self.owner = User.objects.create_user(OWNER_USERNAME, password=PASSWORD)
        passphrase.set_passphrase(PHRASE)

    def post(self, phrase=PHRASE, password=NEW_PASSWORD, repeat=None):
        return self.client.post(
            FORGOT, {"phrase": phrase, "password1": password, "password2": repeat or password}
        )

    def test_the_login_page_links_to_it(self):
        self.assertContains(self.client.get(LOGIN_URL), f'href="{FORGOT}"')
        self.assertContains(self.client.get(LOGIN_URL), "Забыли пароль?")

    def test_the_page_asks_for_the_phrase_and_a_new_password(self):
        html = self.client.get(FORGOT).content.decode()
        for name in ("phrase", "password1", "password2"):
            self.assertIn(f'name="{name}"', html)
        self.assertIn('autocomplete="new-password"', html)

    def test_the_right_phrase_sets_a_new_password_and_logs_in(self):
        response = self.post()
        # no page of the phrase after the recovery: straight to the application, with a short message
        self.assertRedirects(response, reverse("orders:index"), fetch_redirect_response=False)
        messages = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertEqual(messages, ["Пароль изменён"])
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password(NEW_PASSWORD))
        self.assertFalse(self.owner.check_password(PASSWORD))
        self.assertEqual(self.client.get(reverse("clients:list")).status_code, 200)
        self.assertTrue(passphrase.verify(PHRASE))  # the phrase stays until the owner changes it

    def test_case_and_spacing_of_the_phrase_do_not_matter(self):
        self.assertEqual(self.post(phrase="  ТИХАЯ   река Медленно\u00a0течёт ").status_code, 302)

    def test_other_sessions_end_when_the_password_changes(self):
        other = Client()
        other.force_login(self.owner)
        self.assertEqual(other.get(reverse("clients:list")).status_code, 200)
        self.post()
        self.assertEqual(other.get(reverse("clients:list")).status_code, 302)

    def test_a_successful_recovery_clears_the_pauses_of_both_channels(self):
        for _attempt in range(5):
            self.client.post(LOGIN_URL, {"password": "wrong-password"})
        self.assertGreater(throttle.seconds_left(LOGIN), 0)
        self.post(phrase="неверная фраза совсем")
        self.post()
        self.assertEqual(attempts(LOGIN), 0)
        self.assertEqual(attempts(RECOVERY), 0)
        self.assertEqual(throttle.seconds_left(LOGIN), 0)

    def test_a_wrong_phrase_changes_nothing(self):
        response = self.post(phrase="совсем другая фраза")
        self.assertContains(response, "Кодовая фраза не подходит")
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password(PASSWORD))
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(attempts(RECOVERY), 1)

    def test_the_phrase_is_not_sent_back(self):
        response = self.post(phrase="совсем другая фраза")
        self.assertNotContains(response, "совсем другая фраза")

    def test_guessing_the_phrase_is_limited_after_three_attempts(self):
        for _attempt in range(3):
            self.post(phrase="неверная фраза совсем")
        response = self.post()  # the RIGHT phrase during the pause
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response["Retry-After"], "60")
        self.assertContains(response, "Повторите через 1 мин", status_code=429)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password(PASSWORD))
        self.clock.advance(seconds=61)
        self.assertEqual(self.post().status_code, 302)

    def test_the_third_wrong_phrase_announces_the_pause(self):
        self.post(phrase="неверная фраза совсем")
        self.post(phrase="неверная фраза совсем")
        response = self.post(phrase="неверная фраза совсем")
        self.assertContains(response, "Следующая попытка — через 1 мин")

    def test_typos_in_the_new_password_cost_no_attempt(self):
        self.post(repeat="other-password-9")
        self.post(password="12345678")
        self.post(password=PHRASE, repeat=PHRASE)  # the password must not be the phrase
        self.assertEqual(attempts(RECOVERY), 0)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password(PASSWORD))

    def test_the_new_password_must_not_be_the_phrase(self):
        response = self.post(password="Тихая река медленно течёт", repeat="Тихая река медленно течёт")
        self.assertContains(response, "не должен совпадать с кодовой фразой")

    def test_a_locked_login_does_not_block_the_recovery(self):
        for _attempt in range(5):
            self.client.post(LOGIN_URL, {"password": "wrong-password"})
        self.assertEqual(self.client.post(LOGIN_URL, {"password": PASSWORD}).status_code, 429)
        self.assertEqual(self.post().status_code, 302)

    def test_without_a_phrase_the_page_explains_the_console_command(self):
        passphrase.clear_passphrase()
        response = self.client.get(FORGOT)
        self.assertContains(response, "Кодовая фраза не задана")
        self.assertContains(response, "python manage.py changepassword")
        self.assertNotContains(response, 'name="phrase"')
        response = self.post()  # a POST cannot get around it
        self.assertNotContains(response, 'name="phrase"')
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password(PASSWORD))

    def test_a_logged_in_owner_has_nothing_to_recover(self):
        self.client.force_login(self.owner)
        self.assertRedirects(self.client.get(FORGOT), reverse("orders:index"), fetch_redirect_response=False)


# ---------------------------------------------------------------- login limits


class LoginLimitTests(TimeMixin, TestCase):
    def setUp(self):
        self.freeze_time()
        self.owner = User.objects.create_user(OWNER_USERNAME, password=PASSWORD)
        passphrase.set_passphrase(PHRASE)

    def wrong(self):
        return self.client.post(LOGIN_URL, {"password": "wrong-password"})

    def test_four_wrong_passwords_have_no_pause(self):
        for _attempt in range(4):
            response = self.wrong()
            self.assertContains(response, "Неверный пароль")
            self.assertNotContains(response, "Следующая попытка")

    def test_the_fifth_wrong_password_announces_the_pause(self):
        for _attempt in range(4):
            self.wrong()
        self.assertContains(self.wrong(), "Следующая попытка — через 30 с")

    def test_the_pause_refuses_even_the_right_password(self):
        for _attempt in range(5):
            self.wrong()
        response = self.client.post(LOGIN_URL, {"password": PASSWORD})
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response["Retry-After"], "30")
        self.assertContains(response, "Слишком много неудачных попыток. Повторите через 30 с", status_code=429)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_the_page_shows_the_pause_before_typing(self):
        for _attempt in range(5):
            self.wrong()
        self.clock.advance(seconds=10)
        response = self.client.get(LOGIN_URL)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Повторите через 20 с")

    def test_after_the_pause_the_right_password_works_and_resets(self):
        for _attempt in range(5):
            self.wrong()
        self.clock.advance(seconds=31)
        response = self.client.post(LOGIN_URL, {"password": PASSWORD})
        self.assertRedirects(response, reverse("orders:index"), fetch_redirect_response=False)
        self.assertEqual(attempts(), 0)

    def test_a_right_password_in_time_resets_the_count(self):
        for _attempt in range(3):
            self.wrong()
        self.client.post(LOGIN_URL, {"password": PASSWORD})
        self.client.post(reverse("accounts:logout"))
        for _attempt in range(4):
            self.assertNotContains(self.wrong(), "Следующая попытка")

    def test_clearing_cookies_does_not_help(self):
        for _attempt in range(5):
            self.wrong()
        fresh = Client()  # another browser, no cookies: the counter is in the database
        self.assertEqual(fresh.post(LOGIN_URL, {"password": PASSWORD}).status_code, 429)

    def test_the_pause_grows(self):
        for _attempt in range(5):
            self.wrong()
        self.clock.advance(seconds=31)
        self.assertContains(self.wrong(), "через 1 мин")
        self.clock.advance(seconds=61)
        self.assertContains(self.wrong(), "через 2 мин")

    def test_an_empty_password_is_not_an_attempt(self):
        self.client.post(LOGIN_URL, {"password": ""})
        self.assertEqual(attempts(), 0)
