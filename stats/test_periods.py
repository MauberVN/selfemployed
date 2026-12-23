from datetime import date, datetime, timezone as dt_timezone

from django.test import SimpleTestCase

from .periods import chart_range, Period, add_months, build_presets, month_end, read_period

DEFAULT = Period(date(2026, 12, 1), date(2026, 12, 31))


class MonthArithmeticTests(SimpleTestCase):
    def test_add_months_crosses_years(self):
        self.assertEqual(add_months(date(2026, 12, 16), 1), date(2027, 1, 1))
        self.assertEqual(add_months(date(2026, 1, 31), -1), date(2025, 12, 1))
        self.assertEqual(add_months(date(2026, 12, 16), -23), date(2025, 1, 1))

    def test_month_end_handles_february_and_leap_years(self):
        self.assertEqual(month_end(date(2026, 2, 10)), date(2026, 2, 28))
        self.assertEqual(month_end(date(2028, 2, 10)), date(2028, 2, 29))
        self.assertEqual(month_end(date(2026, 12, 1)), date(2026, 12, 31))


class PeriodTests(SimpleTestCase):
    def test_bounds_are_local_midnights_and_the_end_is_exclusive(self):
        period = Period(date(2026, 11, 1), date(2026, 11, 30))
        # Europe/Minsk is UTC+3 all year
        self.assertEqual(period.start_at, datetime(2026, 10, 31, 21, 0, tzinfo=dt_timezone.utc))
        self.assertEqual(period.end_at, datetime(2026, 11, 30, 21, 0, tzinfo=dt_timezone.utc))

    def test_chart_covers_twelve_months_ending_with_the_period(self):
        self.assertEqual(DEFAULT.chart_months(), (date(2026, 1, 1), date(2026, 12, 1)))
        self.assertEqual(Period(date(2026, 3, 5), date(2026, 3, 5)).chart_months(), (date(2025, 4, 1), date(2026, 3, 1)))

    def test_long_period_extends_the_chart_up_to_sixty_months(self):
        self.assertEqual(Period(date(2024, 5, 1), date(2026, 12, 31)).chart_months(), (date(2024, 5, 1), date(2026, 12, 1)))
        first, last = Period(date(2000, 1, 1), date(2026, 12, 31)).chart_months()
        self.assertEqual(last, date(2026, 12, 1))
        self.assertEqual(first, date(2022, 1, 1))


class PresetTests(SimpleTestCase):
    def test_presets(self):
        presets = {p.key: p.period for p in build_presets(date(2026, 12, 16), date(2025, 10, 25))}
        self.assertEqual(presets["month"], Period(date(2026, 12, 1), date(2026, 12, 31)))
        self.assertEqual(presets["prev"], Period(date(2026, 11, 1), date(2026, 11, 30)))
        self.assertEqual(presets["quarter"], Period(date(2026, 10, 1), date(2026, 12, 31)))
        self.assertEqual(presets["year"], Period(date(2026, 1, 1), date(2026, 12, 31)))
        self.assertEqual(presets["all"], Period(date(2025, 10, 25), date(2026, 12, 16)))

    def test_previous_month_in_january(self):
        presets = {p.key: p.period for p in build_presets(date(2027, 1, 10), None)}
        self.assertEqual(presets["prev"], Period(date(2026, 12, 1), date(2026, 12, 31)))
        self.assertEqual(presets["quarter"], Period(date(2026, 11, 1), date(2027, 1, 31)))

    def test_all_time_without_data_is_the_current_month_up_to_today(self):
        presets = {p.key: p.period for p in build_presets(date(2026, 12, 16), None)}
        self.assertEqual(presets["all"], Period(date(2026, 12, 1), date(2026, 12, 16)))


class ReadPeriodTests(SimpleTestCase):
    def test_no_parameters_gives_the_default_without_errors(self):
        choice = read_period({}, DEFAULT)
        self.assertEqual(choice.period, DEFAULT)
        self.assertFalse(choice.has_errors)
        self.assertEqual((choice.start_value, choice.end_value), ("2026-12-01", "2026-12-31"))

    def test_valid_dates(self):
        choice = read_period({"from": "2026-03-10", "to": "2026-04-02"}, DEFAULT)
        self.assertEqual(choice.period, Period(date(2026, 3, 10), date(2026, 4, 2)))
        self.assertFalse(choice.has_errors)

    def test_one_day_period_is_allowed(self):
        self.assertFalse(read_period({"from": "2026-03-10", "to": "2026-03-10"}, DEFAULT).has_errors)

    def test_start_after_end_is_an_error_and_keeps_the_typed_values(self):
        choice = read_period({"from": "2026-04-02", "to": "2026-03-10"}, DEFAULT)
        self.assertTrue(choice.order_error)
        self.assertEqual(choice.period, DEFAULT)
        self.assertEqual((choice.start_value, choice.end_value), ("2026-04-02", "2026-03-10"))

    def test_garbage_and_missing_values(self):
        choice = read_period({"from": "yesterday", "to": ""}, DEFAULT)
        self.assertTrue(choice.start_error)
        self.assertTrue(choice.end_error)
        self.assertEqual(choice.period, DEFAULT)
        self.assertTrue(read_period({"from": "2026-03-10"}, DEFAULT).end_error)
        self.assertTrue(read_period({"to": "2026-03-10"}, DEFAULT).start_error)

    def test_impossible_date(self):
        self.assertTrue(read_period({"from": "2026-02-30", "to": "2026-03-01"}, DEFAULT).start_error)


class ChartRangeTests(SimpleTestCase):
    TODAY = date(2026, 12, 23)

    def test_short_period_stands_in_the_middle(self):
        day = date(2026, 6, 15)
        self.assertEqual(chart_range(Period(day, day), "day", self.TODAY), (date(2026, 6, 12), date(2026, 6, 18)))

    def test_days_that_have_not_come_are_not_shown(self):
        self.assertEqual(
            chart_range(Period(self.TODAY, self.TODAY), "day", self.TODAY), (date(2026, 12, 17), self.TODAY)
        )

    def test_a_future_period_is_shown_whole(self):
        last = date(2026, 12, 31)
        self.assertEqual(chart_range(Period(last, last), "day", self.TODAY), (date(2026, 12, 25), last))

    def test_minimum_of_weeks_and_months(self):
        month = Period(date(2026, 3, 1), date(2026, 3, 31))
        self.assertEqual(chart_range(month, "month", self.TODAY), (date(2025, 10, 1), date(2026, 9, 1)))
        week = Period(date(2026, 3, 2), date(2026, 3, 8))
        self.assertEqual(chart_range(week, "week", self.TODAY), (date(2026, 2, 23), date(2026, 3, 16)))
