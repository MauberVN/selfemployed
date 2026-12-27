"""Deadlines for the calendar (step 4): the period asked for and one calendar event per order.

The page itself is a view; FullCalendar asks the JSON endpoint for the events of the visible
period. Only accepted orders are shown.

Time zones: the application lives in one time zone (settings.TIME_ZONE) and so do the rules, so
the calendar must show exactly the clock time that the server uses, whatever the time zone of
the browser is. FullCalendar is therefore told to work in "UTC" (it converts nothing) and both
directions use wall-clock times of the application time zone: events carry a local time without
an offset, and the period asked for is read as wall-clock time (an offset in it is ignored).
"""

from datetime import datetime, timedelta

from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.utils.formats import date_format
from django.utils.translation import gettext as _

from core.templatetags.ui import display_name

from . import rules

# FullCalendar asks for at most 6 weeks (month view); anything much longer is a mistake.
MAX_WINDOW = timedelta(days=400)

class WindowError(ValueError):
    """The requested period is missing, malformed or too long."""


def _parse_moment(raw: str) -> datetime:
    # A "+" in a query string arrives as a space; an offset "+03:00" must survive that.
    text = (raw or "").strip().replace(" ", "+")
    if not text:
        raise WindowError("missing")
    moment = parse_datetime(text)
    if moment is None:
        day = parse_date(text)
        if day is None:
            raise WindowError("malformed")
        moment = datetime(day.year, day.month, day.day)
    # Wall-clock time of the application time zone (FullCalendar works in "UTC" and sends "Z").
    return timezone.make_aware(moment.replace(tzinfo=None))


def parse_window(params) -> tuple[datetime, datetime]:
    """(start, end) from the query parameters "start" and "end"; the end is exclusive.

    The values are wall-clock times of the application time zone; any offset is ignored.
    """
    try:
        start = _parse_moment(params.get("start"))
        end = _parse_moment(params.get("end"))
    except (ValueError, OverflowError) as error:
        raise WindowError(str(error)) from error
    if end <= start:
        raise WindowError("end is not after start")
    if end - start > MAX_WINDOW:
        raise WindowError("period is too long")
    return start, end


def deadline_event(order) -> dict:
    """One FullCalendar event for an accepted order (order.client must be loaded)."""
    local = timezone.localtime(order.planned_at)
    no_deadline = rules.has_no_deadline(order.accepted_at, order.planned_at)
    name = display_name(order.client)
    if no_deadline:
        when = _("Срока нет, день приёма: %(date)s") % {"date": date_format(local, "SHORT_DATE_FORMAT")}
    else:
        when = _("Срок: %(date)s") % {"date": date_format(local, "SHORT_DATETIME_FORMAT")}
    overdue = rules.is_overdue(order.status, order.accepted_at, order.planned_at)
    tooltip = _("Заказ №%(pk)s, %(client)s. %(when)s") % {"pk": order.pk, "client": name, "when": when}
    if overdue:
        tooltip = f"{tooltip}, {_('срок прошёл')}"
    return {
        "classNames": ["is-overdue"] if overdue else [],
        "id": order.pk,
        "title": name,
        # A date without a time for orders without a deadline: the event sits in the "all day" row.
        # A timed event has the wall-clock time of the application time zone, without an offset.
        "start": local.date().isoformat() if no_deadline else local.replace(tzinfo=None).isoformat(),
        "allDay": no_deadline,
        "url": reverse("orders:detail", args=[order.pk]),
        "extendedProps": {
            "order": f"№{order.pk}",
            "tooltip": tooltip,
        },
    }
