import json
import re
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from orders.models import ArchivedOrder, Order

from .sample_data import build_dataset

User = get_user_model()
NBSP = "\u00a0"
NOVEMBER = {"from": "2026-11-01", "to": "2026-11-30"}


class StatsTestCase(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("owner", password="river-stone-2026")
        self.client.force_login(self.owner)
        self.url = reverse("stats:index")

    def get(self, **params):
        return self.client.get(self.url, params)

    def chart_data(self, response):
        html = response.content.decode()
        raw = re.search(r'<script id="stats-monthly" type="application/json">(.*?)</script>', html, re.S).group(1)
        return json.loads(raw)


class AccessTests(StatsTestCase):
    def test_login_is_required(self):
        self.client.logout()
        self.assertRedirects(self.get(), f"{reverse('accounts:login')}?next={self.url}")

    def test_page_opens_and_the_menu_marks_it(self):
        response = self.get()
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'href="/stats/" aria-current="page"')
        self.assertNotContains(response, "page-wide")  # one width for every page

    def test_other_pages_are_not_wide(self):
        self.assertNotContains(self.client.get(reverse("clients:list")), "page-wide")


class EmptyStateTests(StatsTestCase):
    def test_no_orders_at_all(self):
        response = self.get()
        self.assertContains(response, "Статистики пока нет")
        self.assertContains(response, "Она появится, когда в архиве появится первая запись")
        self.assertNotContains(response, "income-chart")
        self.assertNotContains(response, "chart.umd.js")
        self.assertNotContains(response, "Перейти к заказам")

    def test_a_period_without_orders_turns_the_dates_red(self):
        build_dataset()
        html = self.get(**{"from": "2020-01-01", "to": "2020-01-31"}).content.decode()
        self.assertEqual(html.count('class="form-control is-invalid"'), 2)
        self.assertNotIn('class="form-control is-invalid"', self.get(**NOVEMBER).content.decode())

    def test_orders_exist_but_nothing_in_the_period(self):
        build_dataset()
        response = self.get(**{"from": "2020-01-01", "to": "2020-01-31"})
        self.assertContains(response, "За этот период нет завершённых заказов", count=2)
        self.assertContains(response, f"0,00{NBSP}Б")
        self.assertContains(response, "Нет завершённых заказов", count=2)  # average check, in time
        self.assertContains(response, "Нет закрытых заказов", count=1)
        self.assertNotContains(response, 'id="months-title"')  # no table of empty months


class SummaryRenderingTests(StatsTestCase):
    def setUp(self):
        super().setUp()
        build_dataset()

    def test_figures_of_november(self):
        response = self.get(**NOVEMBER)
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn(f"830,00{NBSP}Б", html)
        self.assertIn(f"930,00{NBSP}Б", html)  # all time
        self.assertIn(f"118,57{NBSP}Б", html)  # average check 830 / 7
        self.assertIn(f"71,4{NBSP}%", html)  # 5 of 7 in time
        self.assertIn(f"22,2{NBSP}%", html)  # 2 of 9 closed orders canceled
        self.assertIn("5 из 7 завершённых", html)
        self.assertIn("2 из 9 закрытых", html)
        self.assertIn("Завершённых заказов: 7", html)

    def test_counts_by_status(self):
        html = self.get(**NOVEMBER).content.decode()
        block = html[html.index('class="counts-list"'):]
        values = re.findall(r"<dd>(\d+)</dd>", block)
        self.assertEqual(values, ["8", "7", "2"])  # accepted, completed, canceled

    def test_average_duration_is_worded(self):
        self.assertContains(self.get(**NOVEMBER), f"1{NBSP}д 14{NBSP}ч")  # ~38 hours

    def test_the_period_is_not_repeated_in_a_sentence(self):
        html = self.get(**NOVEMBER).content.decode()
        self.assertNotIn("Данные за период", html)
        self.assertNotIn("по дате приёма", html)

    def test_services_are_ranked_with_text_values_and_hidden_bars(self):
        html = self.get(**NOVEMBER).content.decode()
        revenue = html[html.index('id="top-revenue-title"'):html.index('id="top-orders-title"')]
        self.assertLess(revenue.index("Диагностика"), revenue.index("Консультация"))
        self.assertLess(revenue.index("Консультация"), revenue.index("Старая услуга"))
        self.assertIn(f"600,00{NBSP}Б", revenue)
        self.assertIn('<span class="rank-bar" aria-hidden="true"><span style="width: 100%"></span></span>', revenue)
        self.assertIn('style="width: 33%"', revenue)  # 200 / 600
        orders = html[html.index('id="top-orders-title"'):]
        self.assertIn('<td class="num" data-value="5">5</td>', orders)

    def test_the_lists_show_every_service(self):
        from catalog.models import Service
        from clients.models import Client
        from orders.services import OrderItemData, create_order, delete_order
        from .sample_data import at

        client = Client.objects.get()
        for number in range(9):
            service = Service.objects.create(name=f"Услуга {number}", price=10 + number, estimated_duration=timedelta(hours=1))
            order = create_order(client, [OrderItemData(service, 1)], accepted_at=at(11, 15, 9))
            Order.objects.filter(pk=order.pk).update(status="completed", completed_at=at(11, 15, 10))
            delete_order(order, archive=True)
        html = self.get(**NOVEMBER).content.decode()
        self.assertEqual(html.count("Услуга 0"), 2)  # even the smallest one is in both lists
        self.assertNotIn("Показаны первые", html)


class ChartTests(StatsTestCase):
    def setUp(self):
        super().setUp()
        build_dataset()

    def test_twelve_months_ending_with_a_longer_period(self):
        data = self.chart_data(self.get(**{"from": "2026-09-15", "to": "2026-11-30"}))
        self.assertEqual(len(data["labels"]), 12)
        self.assertEqual(data["labels"][-1], "дек 2026")  # nothing after the current month
        self.assertEqual(data["labels"][0], "янв 2026")
        self.assertEqual(data["values"][-2], 830.0)
        self.assertEqual(data["counts"][-2], 7)
        self.assertEqual(data["inPeriod"], [False] * 8 + [True] * 3 + [False])

    def test_the_step_follows_the_length_of_the_period(self):
        cases = [
            ("2026-11-02", "2026-11-08", "day", 7),
            ("2026-11-01", "2026-11-30", "day", 30),
            ("2026-01-01", "2026-12-31", "month", 12),
            ("2024-01-01", "2026-12-31", "month", 36),
        ]
        for start, end, unit, steps in cases:
            with self.subTest(unit=unit):
                response = self.get(**{"from": start, "to": end})
                self.assertEqual(response.context["unit"], unit)
                self.assertEqual(len(response.context["month_rows"]), steps)

    def test_a_step_that_does_not_fit_the_period_is_ignored(self):
        self.assertEqual(self.get(**NOVEMBER, g="year").context["unit"], "day")

    def test_months_of_the_period_are_marked(self):
        data = self.chart_data(self.get(**{"from": "2026-10-15", "to": "2026-12-02"}))
        self.assertEqual(data["labels"][-3:], ["окт 2026", "ноя 2026", "дек 2026"])
        self.assertEqual(data["inPeriod"][-3:], [True, True, True])
        self.assertEqual(data["inPeriod"][:-3], [False] * 9)

    def test_a_long_period_widens_the_chart(self):
        data = self.chart_data(self.get(**{"from": "2024-01-01", "to": "2026-12-31", "g": "month"}))
        self.assertEqual(len(data["labels"]), 36)
        self.assertTrue(all(data["inPeriod"]))

    def test_chart_has_a_text_alternative_and_a_table(self):
        html = self.get(**NOVEMBER).content.decode()
        self.assertRegex(html, r'<canvas id="income-chart" role="img" aria-label="Больше всего заработано')
        self.assertIn("Данные по дням", html)
        self.assertIn('data-currency="Б"', html)
        self.assertIn("js/stats-chart.js", html)
        self.assertIn("vendor/chartjs/chart.umd.js", html)

    def test_table_lists_the_steps_in_order_and_marks_the_period(self):
        html = self.get(**NOVEMBER, g="day").content.decode()
        table = html[html.index('id="months-title"'):html.index('id="top-revenue-title"')]
        self.assertLess(table.index("01.11.2026"), table.index("30.11.2026"))
        self.assertIn('data-sort="asc"', table)
        self.assertEqual(table.count("is-in-period"), 30)
        self.assertIn("(в периоде)", table)

    def test_no_chart_when_the_window_has_no_completed_orders(self):
        response = self.get(**{"from": "2010-01-01", "to": "2010-01-31"})
        self.assertNotContains(response, "income-chart")
        self.assertNotContains(response, "chart.umd.js")
        self.assertContains(response, "Здесь нет завершённых заказов.")
        self.assertNotContains(response, 'id="months-title"')

    def test_month_names_are_nominative(self):
        html = self.get(**{"from": "2026-08-01", "to": "2026-11-30"}).content.decode()
        self.assertIn("Август 2026", html)
        self.assertNotIn("Августа 2026", html)


class FilterTests(StatsTestCase):
    def setUp(self):
        super().setUp()
        build_dataset()

    def test_default_period_is_the_current_month(self):
        today = timezone.localdate()
        first = today.replace(day=1)
        response = self.get()
        self.assertEqual(response.context["period"].start, first)
        html = response.content.decode()
        self.assertIn(f'name="from" value="{first:%d.%m.%Y}"', html)
        self.assertRegex(html, r'<a class="chip is-selected" href="[^"]+" aria-current="true"><svg[^>]*>.*?</svg>Этот месяц</a>')

    def test_a_preset_is_selected_only_when_the_dates_match(self):
        today = timezone.localdate()
        year = self.get(**{"from": f"{today.year}-01-01", "to": f"{today.year}-12-31"}).content.decode()
        year = year.split('class="period-fields"')[0]  # the chips of the period
        self.assertEqual(year.count("is-selected"), 1)
        self.assertRegex(year, r'is-selected" href="[^"]+" aria-current="true"><svg[^>]*>.*?</svg>Этот год')
        custom = self.get(**{"from": "2026-11-02", "to": "2026-11-30"}).content.decode()
        self.assertNotIn("is-selected", custom.split('class="period-fields"')[0])
        self.assertNotIn("aria-current=\"true\"><svg", custom)

    def test_all_time_starts_with_the_oldest_order(self):
        html = self.get().content.decode()
        self.assertIn("?from=2026-10-28&amp;to=", html)

    def test_every_chip_is_a_working_link(self):
        for chip in re.findall(r'class="chip[^"]*" href="(\?[^"]+)"', self.get().content.decode()):
            with self.subTest(chip=chip):
                self.assertEqual(self.client.get(self.url + chip.replace("&amp;", "&")).status_code, 200)

    def test_wrong_order_of_dates_is_reported_in_an_alert(self):
        response = self.get(**{"from": "2026-11-30", "to": "2026-11-01"})
        html = response.content.decode()
        self.assertContains(response, 'id="period-error" role="alert"')
        self.assertContains(response, "Начало периода позже его конца.")
        self.assertContains(response, "Пока показан текущий месяц")
        self.assertEqual(html.count('aria-invalid="true" aria-describedby="period-error"'), 2)
        self.assertIn('value="30.11.2026"', html)  # what was typed is kept
        self.assertEqual(response.context["period"].start, timezone.localdate().replace(day=1))
        self.assertNotRegex(html.split('class="period-fields"')[0], r'class="chip is-selected"')

    def test_garbage_dates_do_not_break_the_page(self):
        for params in ({"from": "abc", "to": "def"}, {"from": "2026-02-30", "to": "2026-03-01"}, {"from": "2026-11-01"}):
            with self.subTest(params=params):
                response = self.get(**params)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'role="alert"')

    def test_the_date_fields_are_labelled(self):
        html = self.get().content.decode()
        self.assertIn('<label class="form-label" for="from">С</label>', html)
        self.assertIn('<label class="form-label" for="to">По</label>', html)
        self.assertIn('type="text" id="from" name="from"', html)

    def test_chips_may_wrap(self):
        css = open("static/css/app.css", encoding="utf-8").read()
        self.assertRegex(css, r"\.chip-list \{[^}]*flex-wrap: wrap")


class AccessibilityTests(StatsTestCase):
    def setUp(self):
        super().setUp()
        build_dataset()

    def test_heading_levels_do_not_skip(self):
        html = self.get(**NOVEMBER).content.decode()
        levels = [int(n) for n in re.findall(r"<h([1-6])[ >]", html)]
        self.assertEqual(levels[0], 1)
        self.assertEqual(levels.count(1), 1)
        self.assertEqual(set(levels), {1, 2})

    def test_every_table_has_a_caption_and_scoped_headers(self):
        html = self.get(**NOVEMBER).content.decode()
        tables = re.findall(r"<table.*?</table>", html, re.S)
        self.assertEqual(len(tables), 3)
        for table in tables:
            self.assertIn('<caption class="visually-hidden">', table)
            self.assertNotIn("<th>", table)
            self.assertIn('scope="col"', table)

    def test_scroll_regions_are_reachable_by_keyboard(self):
        html = self.get(**NOVEMBER).content.decode()
        regions = re.findall(r'<div class="table-surface[^"]*" tabindex="0" role="region" aria-label="[^"]+">', html)
        self.assertEqual(len(regions), 3)

    def test_icons_and_bars_are_hidden_from_screen_readers(self):
        html = self.get(**NOVEMBER).content.decode()
        for svg in re.findall(r"<svg[^>]*>", html):
            self.assertIn('aria-hidden="true"', svg)
        self.assertEqual(html.count('class="rank-bar" aria-hidden="true"'), html.count('class="rank-bar"'))

    def test_the_state_is_not_only_a_colour(self):
        html = self.get(**NOVEMBER).content.decode()
        self.assertIn("(в периоде)", html)
        css = open("static/css/app.css", encoding="utf-8").read()
        self.assertNotIn(".table tbody tr.is-in-period > * { font-weight: 600; }", css)

    def test_app_css_keeps_colours_in_variables(self):
        css = open("static/css/app.css", encoding="utf-8").read()
        self.assertNotRegex(css, r"#[0-9A-Fa-f]{3,8}\b(?![-\w])(?=[;\s,)])")
        self.assertNotIn("rgba(", css)

    def test_chart_script_has_no_animation_and_reads_theme_colours(self):
        js = open("static/js/stats-chart.js", encoding="utf-8").read()
        self.assertIn("animation: false", js)
        self.assertIn('getPropertyValue("--se-primary")', js)
        self.assertNotRegex(js, r"#[0-9A-Fa-f]{6}")


class SecurityTests(StatsTestCase):
    def test_parameters_are_not_executed_as_sql(self):
        build_dataset()
        response = self.get(**{"from": "2026-11-01'; DROP TABLE orders; --", "to": "2026-11-30"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(ArchivedOrder.objects.count(), 10)

    def test_the_period_form_is_a_get_form_without_a_csrf_token(self):
        build_dataset()
        html = self.get(**NOVEMBER).content.decode()
        form = html[html.index('<form method="get" class="period-form"'):]
        form = form[:form.index("</form>")]
        self.assertNotIn("csrfmiddlewaretoken", form)
