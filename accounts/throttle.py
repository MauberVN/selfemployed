"""Limiting of password and code-phrase guesses: a pause that grows with every failed attempt.

Two independent channels, so that a locked login never blocks the recovery page (a person who
forgot the password lands on the login lock first, then goes to "Forgot password?"):

* ``login``    - every check of the CURRENT PASSWORD (login page, change of password, of phrase);
* ``recovery`` - every check of the CODE PHRASE on the recovery page (stricter: the phrase can
  reset the password).

How it works.  An attempt is counted when it STARTS (``begin_attempt``), before the secret is
compared.  Counting after the comparison would let a client send many requests at once: they all
pass the check while the counter is still low.  Here the counter row is locked
(``SELECT ... FOR UPDATE``), so the requests queue up, and from the ``free``-th attempt on the row
carries ``locked_until``: parallel requests see the lock and are refused without any comparison.
A successful check resets the channel.  Pauses double: ``base, 2*base, 4*base, ...`` up to ``max``.
Attempts older than ``FORGET_AFTER`` are forgotten (a typo last month must not count today).

The counters are global, not per client address: there is a single owner and the application
usually runs on one computer, so an address means nothing.  The price: someone who can reach the
login page can keep it locked (at most ``max`` seconds at a time).  The console command
``changepassword`` resets both channels, so the owner can always get in.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from .models import AttemptCounter

LOGIN = AttemptCounter.LOGIN
RECOVERY = AttemptCounter.RECOVERY

FORGET_AFTER = timedelta(hours=1)


@dataclass(frozen=True)
class Policy:
    free: int  # the attempt with this number is the last one without a pause before the next
    base_seconds: int
    max_seconds: int


POLICIES = {
    LOGIN: Policy(free=5, base_seconds=30, max_seconds=15 * 60),
    RECOVERY: Policy(free=3, base_seconds=60, max_seconds=30 * 60),
}


class Locked(Exception):
    """New attempts are refused for ``seconds`` more seconds."""

    def __init__(self, seconds: int):
        super().__init__(seconds)
        self.seconds = seconds


class Wrong(Exception):
    """The secret is wrong; the next attempt is possible after ``wait`` seconds (0 = at once)."""

    def __init__(self, wait: int = 0):
        super().__init__(wait)
        self.wait = wait


def _now():
    return timezone.now()


def pause_seconds(channel: str, attempts: int) -> int:
    """The pause that starts with attempt number ``attempts`` (0 = none)."""
    policy = POLICIES[channel]
    if attempts < policy.free:
        return 0
    return min(policy.max_seconds, policy.base_seconds * 2 ** min(attempts - policy.free, 20))


def begin_attempt(channel: str) -> None:
    """Count one attempt; raise ``Locked`` if new attempts are refused at the moment."""
    now = _now()
    with transaction.atomic():
        counter, _created = AttemptCounter.objects.select_for_update().get_or_create(channel=channel)
        if counter.locked_until and counter.locked_until > now:
            raise Locked(math.ceil((counter.locked_until - now).total_seconds()))
        if counter.last_attempt_at and now - counter.last_attempt_at > FORGET_AFTER:
            counter.attempts = 0
        counter.attempts += 1
        counter.last_attempt_at = now
        pause = pause_seconds(channel, counter.attempts)
        counter.locked_until = now + timedelta(seconds=pause) if pause else None
        counter.save()


def reset(channel: str) -> None:
    AttemptCounter.objects.filter(channel=channel).update(
        attempts=0, last_attempt_at=None, locked_until=None
    )


def seconds_left(channel: str) -> int:
    """How long new attempts are refused (0 = they are possible now)."""
    locked_until = (
        AttemptCounter.objects.filter(channel=channel).values_list("locked_until", flat=True).first()
    )
    if not locked_until:
        return 0
    return max(0, math.ceil((locked_until - _now()).total_seconds()))


def attempt(channel: str, verify: Callable[[], bool]) -> None:
    """One guarded check: count it, run ``verify()``, reset the channel on success.

    Raises ``Locked`` (refused, ``verify`` was not called) or ``Wrong`` (``verify`` said no).
    """
    begin_attempt(channel)
    if verify():
        reset(channel)
        return
    raise Wrong(seconds_left(channel))


# ---- texts ----


def format_wait(seconds: int) -> str:
    """30 -> '30 с', 90 -> '1 мин 30 с', 120 -> '2 мин'."""
    minutes, rest = divmod(max(0, int(seconds)), 60)
    parts = []
    if minutes:
        parts.append(_("%(n)d мин") % {"n": minutes})
    if rest or not minutes:
        parts.append(_("%(n)d с") % {"n": rest})
    return " ".join(parts)


def locked_message(seconds: int) -> str:
    return _("Слишком много неудачных попыток. Повторите через %(wait)s.") % {"wait": format_wait(seconds)}


def wrong_message(base: str, wait: int) -> str:
    """The error of a wrong secret; when a pause has just started, it says so."""
    if not wait:
        return base
    return _("%(base)s Следующая попытка — через %(wait)s.") % {"base": base, "wait": format_wait(wait)}
