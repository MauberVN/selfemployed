"""The attempt limiter: pauses that grow, reset, channels (accounts/throttle.py)."""

from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from unittest import mock

from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase

from . import throttle
from .models import AttemptCounter
from .throttle import LOGIN, RECOVERY

T0 = datetime(2026, 12, 19, 12, 0, 0, tzinfo=dt_timezone.utc)


class Clock:
    """A clock for the tests: ``clock.now`` is what the limiter sees."""

    def __init__(self):
        self.now = T0

    def advance(self, **kwargs):
        self.now += timedelta(**kwargs)

    def __call__(self):
        return self.now


class PauseTableTests(SimpleTestCase):
    def test_login_pauses_double_up_to_the_cap(self):
        expected = {1: 0, 2: 0, 3: 0, 4: 0, 5: 30, 6: 60, 7: 120, 8: 240, 9: 480, 10: 900, 11: 900, 500: 900}
        for attempts, seconds in expected.items():
            with self.subTest(attempts=attempts):
                self.assertEqual(throttle.pause_seconds(LOGIN, attempts), seconds)

    def test_recovery_is_stricter(self):
        expected = {1: 0, 2: 0, 3: 60, 4: 120, 5: 240, 6: 480, 7: 960, 8: 1800, 9: 1800, 10_000: 1800}
        for attempts, seconds in expected.items():
            with self.subTest(attempts=attempts):
                self.assertEqual(throttle.pause_seconds(RECOVERY, attempts), seconds)

    def test_recovery_starts_earlier_and_waits_longer_than_login(self):
        self.assertLess(throttle.POLICIES[RECOVERY].free, throttle.POLICIES[LOGIN].free)
        self.assertGreater(throttle.POLICIES[RECOVERY].max_seconds, throttle.POLICIES[LOGIN].max_seconds)

    def test_the_forgetting_window_is_longer_than_every_pause(self):
        # otherwise waiting out one pause would also wipe the count
        for policy in throttle.POLICIES.values():
            self.assertGreater(throttle.FORGET_AFTER.total_seconds(), policy.max_seconds)


class WaitTextTests(SimpleTestCase):
    def test_format_wait(self):
        self.assertEqual(throttle.format_wait(0), "0 с")
        self.assertEqual(throttle.format_wait(30), "30 с")
        self.assertEqual(throttle.format_wait(60), "1 мин")
        self.assertEqual(throttle.format_wait(90), "1 мин 30 с")
        self.assertEqual(throttle.format_wait(900), "15 мин")

    def test_messages(self):
        self.assertEqual(
            throttle.locked_message(90), "Слишком много неудачных попыток. Повторите через 1 мин 30 с."
        )
        self.assertEqual(throttle.wrong_message("Неверно.", 0), "Неверно.")
        self.assertEqual(throttle.wrong_message("Неверно.", 30), "Неверно. Следующая попытка — через 30 с.")


class LimiterTests(TestCase):
    def setUp(self):
        self.clock = Clock()
        patcher = mock.patch("accounts.throttle._now", self.clock)
        patcher.start()
        self.addCleanup(patcher.stop)

    def counter(self, channel=LOGIN):
        return AttemptCounter.objects.get(channel=channel)

    def fail(self, channel=LOGIN):
        with self.assertRaises(throttle.Wrong) as caught:
            throttle.attempt(channel, lambda: False)
        return caught.exception.wait

    def test_four_attempts_in_a_row_have_no_pause(self):
        for _attempt in range(4):
            self.assertEqual(self.fail(), 0)
        self.assertIsNone(self.counter().locked_until)
        self.assertEqual(throttle.seconds_left(LOGIN), 0)

    def test_the_fifth_attempt_starts_a_pause_and_says_so(self):
        for _attempt in range(4):
            self.fail()
        self.assertEqual(self.fail(), 30)  # the fifth: wrong, and the next one waits 30 s
        self.assertEqual(throttle.seconds_left(LOGIN), 30)

    def test_during_the_pause_nothing_is_compared(self):
        for _attempt in range(5):
            self.fail()
        verify = mock.Mock(return_value=True)  # even the RIGHT secret is refused during a pause
        with self.assertRaises(throttle.Locked) as caught:
            throttle.attempt(LOGIN, verify)
        verify.assert_not_called()
        self.assertEqual(caught.exception.seconds, 30)
        self.clock.advance(seconds=10)
        with self.assertRaises(throttle.Locked) as caught:
            throttle.attempt(LOGIN, verify)
        self.assertEqual(caught.exception.seconds, 20)
        verify.assert_not_called()

    def test_refused_attempts_are_not_counted(self):
        for _attempt in range(5):
            self.fail()
        for _again in range(3):
            with self.assertRaises(throttle.Locked):
                throttle.begin_attempt(LOGIN)
        self.assertEqual(self.counter().attempts, 5)

    def test_after_the_pause_the_next_failure_doubles_it(self):
        for _attempt in range(5):
            self.fail()
        self.clock.advance(seconds=31)
        self.assertEqual(self.fail(), 60)
        self.clock.advance(seconds=61)
        self.assertEqual(self.fail(), 120)

    def test_the_pause_never_exceeds_the_cap(self):
        for _attempt in range(5):
            self.fail()
        for _round in range(12):
            self.clock.advance(seconds=throttle.seconds_left(LOGIN) + 1)
            self.assertLessEqual(self.fail(), 900)
        self.assertEqual(throttle.seconds_left(LOGIN), 900)

    def test_success_resets_everything(self):
        for _attempt in range(5):
            self.fail()
        self.clock.advance(seconds=31)
        throttle.attempt(LOGIN, lambda: True)
        row = self.counter()
        self.assertEqual((row.attempts, row.last_attempt_at, row.locked_until), (0, None, None))
        self.assertEqual(self.fail(), 0)  # the count starts again

    def test_success_before_the_pause_also_resets(self):
        self.fail()
        self.fail()
        throttle.attempt(LOGIN, lambda: True)
        self.assertEqual(self.counter().attempts, 0)

    def test_an_attempt_is_counted_before_the_secret_is_compared(self):
        """What makes parallel guessing useless: the count is already there while we compare."""
        seen = []

        def verify():
            seen.append(AttemptCounter.objects.get(channel=LOGIN).attempts)
            return False

        for _attempt in range(3):
            with self.assertRaises(throttle.Wrong):
                throttle.attempt(LOGIN, verify)
        self.assertEqual(seen, [1, 2, 3])

    def test_the_fifth_attempt_is_locked_while_it_is_being_compared(self):
        for _attempt in range(4):
            self.fail()

        def verify():  # a second request arrives while the fifth one is being compared
            with self.assertRaises(throttle.Locked):
                throttle.begin_attempt(LOGIN)
            return False

        with self.assertRaises(throttle.Wrong):
            throttle.attempt(LOGIN, verify)

    def test_old_attempts_are_forgotten(self):
        for _attempt in range(4):
            self.fail()
        self.clock.advance(hours=1, minutes=1)
        for _attempt in range(4):  # four more are free again, not "the fifth"
            self.assertEqual(self.fail(), 0)
        self.assertEqual(self.counter().attempts, 4)

    def test_recent_attempts_are_not_forgotten(self):
        for _attempt in range(4):
            self.fail()
        self.clock.advance(minutes=59)
        self.assertEqual(self.fail(), 30)

    def test_channels_are_independent(self):
        for _attempt in range(3):
            self.fail(RECOVERY)
        self.assertGreater(throttle.seconds_left(RECOVERY), 0)
        self.assertEqual(throttle.seconds_left(LOGIN), 0)
        throttle.attempt(LOGIN, lambda: True)  # a login is possible while recovery is paused
        with self.assertRaises(throttle.Locked):
            throttle.begin_attempt(RECOVERY)

    def test_recovery_pauses_after_the_third_attempt(self):
        self.fail(RECOVERY)
        self.fail(RECOVERY)
        self.assertEqual(self.fail(RECOVERY), 60)

    def test_reset_of_one_channel_leaves_the_other(self):
        for channel in (LOGIN, RECOVERY):
            for _attempt in range(3):
                self.fail(channel)
        throttle.reset(RECOVERY)
        self.assertEqual(self.counter(RECOVERY).attempts, 0)
        self.assertEqual(self.counter(LOGIN).attempts, 3)

    def test_reset_and_seconds_left_without_a_row(self):
        throttle.reset(LOGIN)  # no row yet: nothing happens
        self.assertEqual(throttle.seconds_left(LOGIN), 0)

    def test_unknown_channel_is_refused_by_the_database(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            AttemptCounter.objects.create(channel="other")
