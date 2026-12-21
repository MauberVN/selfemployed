"""Statistics queries: thin Python wrappers over the views and SQL functions of migration 0001.

All figures are calculated by PostgreSQL (working tables + archive through UNION ALL views); this
module only passes the period and shapes the rows. Every query is parameterised.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

from django.conf import settings
from django.db import connection

from .periods import Period

ZERO = Decimal("0")


@dataclass(frozen=True)
class Summary:
    income: Decimal
    completed_count: int
    avg_check: Optional[Decimal]
    avg_duration: Optional[timedelta]
    in_time_count: int
    accepted_count: int
    canceled_count: int

    @property
    def closed_count(self) -> int:
        """Orders closed in the period: completed + canceled."""
        return self.completed_count + self.canceled_count

    @property
    def in_time_share(self) -> Optional[Decimal]:
        """Share of completed orders finished within their deadline (0..1), None if no orders."""
        if not self.completed_count:
            return None
        return Decimal(self.in_time_count) / Decimal(self.completed_count)

    @property
    def canceled_share(self) -> Optional[Decimal]:
        """Share of canceled orders among the orders closed in the period (0..1)."""
        if not self.closed_count:
            return None
        return Decimal(self.canceled_count) / Decimal(self.closed_count)


@dataclass(frozen=True)
class MonthRow:
    month: date
    income: Decimal
    completed_count: int


@dataclass(frozen=True)
class ServiceRow:
    name: str
    revenue: Decimal
    orders_count: int
    units: int


def _rows(sql: str, params: list) -> list[tuple]:
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        return cursor.fetchall()


def summary(period: Period) -> Summary:
    (row,) = _rows("SELECT * FROM stats_summary(%s, %s)", [period.start_at, period.end_at])
    return Summary(*row)


def total_income() -> Decimal:
    """Income of all completed orders ever (working tables + archive)."""
    (row,) = _rows("SELECT income FROM stats_summary('-infinity'::timestamptz, 'infinity'::timestamptz)", [])
    return row[0]


def monthly(first_month: date, last_month: date) -> list[MonthRow]:
    rows = _rows("SELECT * FROM stats_monthly(%s, %s, %s)", [first_month, last_month, settings.TIME_ZONE])
    return [MonthRow(*row) for row in rows]


def series(unit: str, first: date, last: date) -> list[MonthRow]:
    """Income by day, week or year (``month`` is the first day of the step)."""
    step = {"day": "1 day", "week": "1 week", "year": "1 year"}[unit]
    rows = _rows(
        "SELECT b.d::date, COALESCE(SUM(c.total_amount), 0), COUNT(c.order_id)"
        "  FROM generate_series(%s::date::timestamp, %s::date::timestamp, %s::interval) AS b(d)"
        "  LEFT JOIN v_completed_orders c"
        "    ON c.completed_at >= (b.d AT TIME ZONE %s)"
        "   AND c.completed_at < ((b.d + %s::interval) AT TIME ZONE %s)"
        " GROUP BY b.d ORDER BY b.d",
        [first, last, step, settings.TIME_ZONE, step, settings.TIME_ZONE],
    )
    return [MonthRow(*row) for row in rows]


def services(period: Period) -> list[ServiceRow]:
    rows = _rows("SELECT * FROM stats_top_services(%s, %s)", [period.start_at, period.end_at])
    return [ServiceRow(*row) for row in rows]


def top_by_revenue(rows: list[ServiceRow]) -> list[ServiceRow]:
    return sorted(rows, key=lambda r: (-r.revenue, r.name))


def top_by_orders(rows: list[ServiceRow]) -> list[ServiceRow]:
    return sorted(rows, key=lambda r: (-r.orders_count, -r.revenue, r.name))


def earliest_order_date() -> Optional[date]:
    """The local date of the oldest order (working tables or archive), None if there are none."""
    (row,) = _rows(
        "SELECT (MIN(accepted_at) AT TIME ZONE %s)::date FROM v_order_intake", [settings.TIME_ZONE]
    )
    return row[0]
