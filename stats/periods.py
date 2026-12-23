"""The period of the statistics page: parsing of the filter and the ready-made periods.

A period is a pair of calendar dates in the local time zone (Europe/Minsk), both inclusive.
For the database it becomes the half-open interval [start of the first day, start of the day
after the last one).
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Optional

from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

MAX_CHART_MONTHS = 60
DEFAULT_CHART_MONTHS = 12


def add_months(day: date, months: int) -> date:
    """The first day of the month that is `months` months away from the month of `day`."""
    index = day.year * 12 + (day.month - 1) + months
    return date(index // 12, index % 12 + 1, 1)


def month_end(day: date) -> date:
    return add_months(day, 1) - timedelta(days=1)


@dataclass(frozen=True)
class Period:
    start: date  # inclusive
    end: date  # inclusive

    def _local_midnight(self, day: date) -> datetime:
        return timezone.make_aware(datetime.combine(day, time.min))

    @property
    def start_at(self) -> datetime:
        return self._local_midnight(self.start)

    @property
    def end_at(self) -> datetime:
        """Exclusive upper bound: the start of the day after the last day."""
        return self._local_midnight(self.end + timedelta(days=1))

    def chart_months(self) -> tuple[date, date]:
        """First and last month of the income chart.

        Normally the 12 months that end with the month of the period; if the period is longer,
        the chart covers it whole (at most 60 months, counted back from the last month).
        """
        last = self.end.replace(day=1)
        first = min(self.start.replace(day=1), add_months(last, -(DEFAULT_CHART_MONTHS - 1)))
        first = max(first, add_months(last, -(MAX_CHART_MONTHS - 1)))
        return first, last


@dataclass(frozen=True)
class Preset:
    key: str
    label: str
    period: Period


def build_presets(today: date, earliest: Optional[date]) -> list[Preset]:
    """Ready-made periods shown as chips. All of them end with the end of the current period unit
    (the month or the year), except \"all time\", which ends today."""
    this_month = Period(today.replace(day=1), month_end(today))
    previous = add_months(today, -1)
    presets = [
        Preset("month", gettext_lazy("Этот месяц"), this_month),
        Preset("prev", gettext_lazy("Прошлый месяц"), Period(previous, month_end(previous))),
        Preset("quarter", gettext_lazy("3 месяца"), Period(add_months(today, -2), month_end(today))),
        Preset("year", gettext_lazy("Этот год"), Period(date(today.year, 1, 1), date(today.year, 12, 31))),
    ]
    first = min(earliest, today) if earliest else today.replace(day=1)
    presets.append(Preset("all", gettext_lazy("Всё время"), Period(first, today)))
    return presets


@dataclass(frozen=True)
class PeriodChoice:
    """What the page uses: the period, the values for the date fields and the input errors."""

    period: Period
    start_value: str
    end_value: str
    start_error: str = ""
    end_error: str = ""
    order_error: str = ""

    @property
    def has_errors(self) -> bool:
        return bool(self.start_error or self.end_error or self.order_error)


def _parse(value: str) -> Optional[date]:
    # the date fields send "dd.mm.yyyy", the links of the ready-made periods "yyyy-mm-dd"
    try:
        if "." in value:
            return datetime.strptime(value, "%d.%m.%Y").date()
        return date.fromisoformat(value)
    except ValueError:
        return None


def read_period(params, default: Period) -> PeriodChoice:
    """Read ?from=YYYY-MM-DD&to=YYYY-MM-DD. Any mistake leaves the default period in use and is
    reported next to the field (the page is still shown)."""
    raw_start = (params.get("from") or "").strip()
    raw_end = (params.get("to") or "").strip()
    if not raw_start and not raw_end:
        return PeriodChoice(default, default.start.isoformat(), default.end.isoformat())

    start = end = None
    start_error = end_error = order_error = ""
    if not raw_start:
        start_error = _("Укажите начало периода")
    else:
        start = _parse(raw_start)
        if start is None:
            start_error = _("Введите дату в формате ДД.ММ.ГГГГ")
    if not raw_end:
        end_error = _("Укажите конец периода")
    else:
        end = _parse(raw_end)
        if end is None:
            end_error = _("Введите дату в формате ДД.ММ.ГГГГ")
    if start and end and start > end:
        order_error = _("Начало периода позже его конца. Поменяйте даты местами.")

    if start_error or end_error or order_error:
        return PeriodChoice(default, raw_start, raw_end, start_error, end_error, order_error)
    return PeriodChoice(Period(start, end), start.isoformat(), end.isoformat())


# ---- the chart follows the length of the period ----

MAX_MONTH_BUCKETS = 600


def chart_units(period: Period) -> list[str]:
    """The steps the chart offers for the period; the first one is used unless chosen."""
    days = (period.end - period.start).days + 1
    if days <= 7:
        return ["day"]
    if days <= 31:
        return ["day", "week"]
    if days <= 366:
        return ["month"]
    return ["month", "year"]


# The fewest steps the chart shows: a short period stands among its neighbours.
MIN_STEPS = {"day": 7, "week": 4, "month": 12, "year": 1}


def default_unit(period: Period) -> str:
    """The step shown when none is chosen: weeks for a month, years for a long period."""
    units = chart_units(period)
    days = (period.end - period.start).days + 1
    return "week" if "week" in units else "year" if days > 366 else units[0]


def _step_start(day: date, unit: str) -> date:
    if unit == "day":
        return day
    if unit == "week":
        return day - timedelta(days=day.weekday())
    if unit == "month":
        return day.replace(day=1)
    return date(day.year, 1, 1)


def _shift(start: date, unit: str, steps: int) -> date:
    if unit == "day":
        return start + timedelta(days=steps)
    if unit == "week":
        return start + timedelta(weeks=steps)
    if unit == "month":
        return add_months(start, steps)
    return date(start.year + steps, 1, 1)


def _distance(first: date, last: date, unit: str) -> int:
    if unit == "day":
        return (last - first).days
    if unit == "week":
        return (last - first).days // 7
    if unit == "month":
        return (last.year - first.year) * 12 + last.month - first.month
    return last.year - first.year


def chart_range(period: Period, unit: str, today: Optional[date] = None) -> tuple[date, date]:
    """The first day of the first and of the last step shown.

    The period stands in the middle of at least MIN_STEPS steps.  Steps that have not begun yet
    are not shown unless they belong to the period; the missing ones are then added before it.
    """
    today = today or timezone.localdate()
    first, last = _step_start(period.start, unit), _step_start(period.end, unit)
    missing = max(MIN_STEPS[unit] - (_distance(first, last, unit) + 1), 0)
    latest = max(last, _step_start(today, unit))
    after = min(missing - missing // 2, _distance(last, latest, unit))
    first, last = _shift(first, unit, -(missing - after)), _shift(last, unit, after)
    if unit == "month":
        first = max(first, add_months(last, -(MAX_MONTH_BUCKETS - 1)))
    return first, last


def step_end(start: date, unit: str) -> date:
    """The last day of the step that begins on ``start``."""
    if unit == "day":
        return start
    if unit == "week":
        return start + timedelta(days=6)
    if unit == "month":
        return month_end(start)
    return date(start.year, 12, 31)
