"""Business rules about deadlines, in one place (Python and SQL versions must agree).

An order is "overdue" when it is still accepted and its planned date has passed.
If the order has no deadline in practice (planned date == accepted date, e.g. all its services
have no estimated duration), the deadline is "the same day": dates are compared (in the local
time zone, Europe/Minsk), not moments. Such an order becomes overdue from the next day.

The same rule decides whether a completed order was finished in time (statistics, step 5).
"""

from datetime import timedelta

from django.db.models import F, Q
from django.utils import timezone

ACCEPTED = "accepted"

# States of the deadline of an accepted order (used by the calendar, step 4).
OVERDUE = "overdue"
SOON = "soon"
ON_TIME = "ontime"

# "Soon" = the deadline is within this time from now.
SOON_WINDOW = timedelta(hours=24)


def has_no_deadline(accepted_at, planned_at) -> bool:
    """True when the planned date equals the accepted date (no real deadline)."""
    return accepted_at is not None and planned_at is not None and planned_at == accepted_at


def is_overdue(status, accepted_at, planned_at, now=None) -> bool:
    if status != ACCEPTED or planned_at is None:
        return False
    now = now or timezone.now()
    if has_no_deadline(accepted_at, planned_at):
        return timezone.localdate(now) > timezone.localdate(planned_at)
    return now > planned_at


def deadline_state(status, accepted_at, planned_at, now=None):
    """State of the deadline of an order: OVERDUE, SOON or ON_TIME; None if it is not accepted.

    Overdue is decided by is_overdue(). Otherwise the deadline is "soon" when it is at most
    SOON_WINDOW away; an order without a deadline (planned == accepted) is "soon" on its
    day, because the day itself is the deadline.
    """
    if status != ACCEPTED or planned_at is None:
        return None
    now = now or timezone.now()
    if is_overdue(status, accepted_at, planned_at, now):
        return OVERDUE
    if has_no_deadline(accepted_at, planned_at):
        return SOON if timezone.localdate(planned_at) <= timezone.localdate(now) else ON_TIME
    return SOON if planned_at - now <= SOON_WINDOW else ON_TIME


def finished_in_time(accepted_at, planned_at, completed_at) -> bool:
    """Was a completed order finished within its deadline?"""
    if has_no_deadline(accepted_at, planned_at):
        return timezone.localdate(completed_at) <= timezone.localdate(planned_at)
    return completed_at <= planned_at


def overdue_q(now=None) -> Q:
    """The same rule as is_overdue(), as a filter for Order querysets."""
    now = now or timezone.now()
    today = timezone.localdate(now)
    return Q(status=ACCEPTED) & (
        (Q(planned_at__gt=F("accepted_at")) & Q(planned_at__lt=now))
        | (Q(planned_at=F("accepted_at")) & Q(planned_at__date__lt=today))
    )
