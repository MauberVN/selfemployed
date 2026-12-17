"""EXPLAIN ANALYZE of the statistics queries, with and without the indexes (for the report).

    python manage.py explain_stats                     # the current month
    python manage.py explain_stats --from 2026-03-01 --to 2026-03-31

Each statistics function is a single SQL statement. The command reads its text from pg_proc
(the very text the application runs), PREPAREs it and prints EXPLAIN (ANALYZE, BUFFERS). Then the
partial indexes used by statistics are dropped INSIDE A TRANSACTION, the plans are printed again
and the transaction is rolled back: nothing is changed in the database, but the indexes are
locked for a moment, so do not run it while the application is busy.

For a meaningful comparison fill the database first:  python manage.py seed_demo --orders 10000 --months 36
"""

import re
from datetime import date, datetime

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

from stats.periods import Period, build_presets
from stats import queries

# partial indexes that serve the statistics (see orders/models.py)
INDEXES = ["orders_completed_at_idx", "archived_completed_at_idx", "archived_canceled_at_idx"]


def _date(value: str) -> date:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise CommandError(f"Not a date (YYYY-MM-DD): {value}") from exc


class Command(BaseCommand):
    help = "Print EXPLAIN ANALYZE plans of the statistics queries with and without the indexes."

    def add_arguments(self, parser):
        parser.add_argument("--from", dest="start", help="first day of the period, YYYY-MM-DD (default: this month)")
        parser.add_argument("--to", dest="end", help="last day of the period, YYYY-MM-DD (default: this month)")
        parser.add_argument("--no-compare", action="store_true", help="only the plans with the indexes")

    def handle(self, *args, **options):
        default = build_presets(timezone.localdate(), None)[0].period
        period = Period(
            _date(options["start"]) if options["start"] else default.start,
            _date(options["end"]) if options["end"] else default.end,
        )
        if period.start > period.end:
            raise CommandError("--from is later than --to.")
        first_month, last_month = period.chart_months()
        cases = [
            ("stats_summary", "timestamptz, timestamptz", [period.start_at, period.end_at]),
            ("stats_monthly", "date, date, text", [first_month, last_month, settings.TIME_ZONE]),
            ("stats_top_services", "timestamptz, timestamptz", [period.start_at, period.end_at]),
        ]

        with connection.cursor() as cursor:
            cursor.execute("SELECT (SELECT count(*) FROM orders), (SELECT count(*) FROM archived_orders)")
            live, archived = cursor.fetchone()
        self.stdout.write(f"Data: {live} working orders, {archived} archived orders.")
        self.stdout.write(f"Period: {period.start} - {period.end}; chart months: {first_month:%Y-%m} - {last_month:%Y-%m}.\n")

        with_indexes = self._run_all(cases, "WITH INDEXES")
        if options["no_compare"]:
            return

        without = {}
        with transaction.atomic():
            with connection.cursor() as cursor:
                for name in INDEXES:
                    cursor.execute(f'DROP INDEX "{name}"')
            without = self._run_all(cases, "WITHOUT INDEXES (dropped inside a transaction, rolled back afterwards)")
            transaction.set_rollback(True)

        self.stdout.write(self.style.MIGRATE_HEADING("\nSummary, execution time in ms (second run of each query)"))
        self.stdout.write(f"{'function':<22}{'with indexes':>14}{'without':>14}")
        for name, _types, _params in cases:
            self.stdout.write(f"{name:<22}{with_indexes[name]:>14}{without[name]:>14}")
        self.stdout.write("The indexes are untouched (the transaction was rolled back).")

    def _run_all(self, cases, title):
        self.stdout.write(self.style.MIGRATE_HEADING(f"=== {title} ==="))
        times = {}
        for name, types, params in cases:
            plan = self._explain(name, types, params)
            self.stdout.write(self.style.SQL_KEYWORD(f"\n--- {name} ---"))
            self.stdout.write(plan)
            match = re.search(r"Execution Time: ([0-9.]+) ms", plan)
            times[name] = match.group(1) if match else "?"
        return times

    def _explain(self, name, types, params):
        """EXPLAIN ANALYZE of a function body; the statement is run twice (warm cache) and the
        second plan is returned."""
        with connection.cursor() as cursor:
            cursor.execute("SELECT prosrc FROM pg_proc WHERE proname = %s", [name])
            row = cursor.fetchone()
            if row is None:
                raise CommandError(f"Function {name} not found: run `python manage.py migrate`.")
            cursor.execute("DEALLOCATE ALL")
            cursor.execute(f"PREPARE explain_target({types}) AS {row[0]}")
            marks = ", ".join(["%s"] * len(params))
            plan = ""
            for _ in range(2):
                cursor.execute(f"EXPLAIN (ANALYZE, BUFFERS) EXECUTE explain_target({marks})", params)
                plan = "\n".join(line[0] for line in cursor.fetchall())
            cursor.execute("DEALLOCATE ALL")
        return plan
