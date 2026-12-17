from io import StringIO

from django.core.management import CommandError, call_command
from django.db import connection
from django.test import TestCase

from .management.commands.explain_stats import INDEXES
from .sample_data import build_dataset


def run(**options):
    out = StringIO()
    call_command("explain_stats", stdout=out, **options)
    return out.getvalue()


def existing_indexes():
    with connection.cursor() as cursor:
        cursor.execute("SELECT indexname FROM pg_indexes WHERE indexname = ANY(%s)", [INDEXES])
        return {row[0] for row in cursor.fetchall()}


class ExplainStatsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        build_dataset()

    def test_prints_plans_and_a_summary(self):
        text = run(start="2026-11-01", end="2026-11-30")
        for name in ("stats_summary", "stats_monthly", "stats_top_services"):
            self.assertIn(f"--- {name} ---", text)
        self.assertIn("WITH INDEXES", text)
        self.assertIn("WITHOUT INDEXES", text)
        self.assertIn("Execution Time:", text)
        self.assertIn("Summary, execution time in ms", text)

    def test_indexes_are_untouched_afterwards(self):
        before = existing_indexes()
        self.assertEqual(before, set(INDEXES))
        run(start="2026-11-01", end="2026-11-30")
        self.assertEqual(existing_indexes(), before)

    def test_no_compare_skips_the_second_run(self):
        text = run(no_compare=True)
        self.assertNotIn("WITHOUT INDEXES", text)

    def test_bad_arguments(self):
        with self.assertRaises(CommandError):
            run(start="2026-11-30", end="2026-11-01")
        with self.assertRaises(CommandError):
            run(start="yesterday")
