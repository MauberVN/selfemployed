"""Calendar of deadlines (step 4): the state rule, the JSON endpoint, the page and its files."""

import json
import re
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from catalog.models import Service
from clients.models import Client

from . import rules
from .deadlines import WindowError, parse_window
from .models import Order
from .services import OrderItemData, change_status, create_order

User = get_user_model()
MINSK = ZoneInfo("Europe/Minsk")


def at(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=MINSK)


class DeadlineStateTests(SimpleTestCase):
    now = at(16, 12)

    def state(self, accepted, planned, status="accepted"):
        return rules.deadline_state(status, accepted, planned, self.now)

    def test_only_accepted_orders_have_a_state(self):
        self.assertIsNone(self.state(at(15, 9), at(17, 9), status="completed"))
        self.assertIsNone(self.state(at(15, 9), at(17, 9), status="canceled"))

    def test_a_passed_deadline_is_overdue(self):
        self.assertEqual(self.state(at(15, 9), at(16, 11)), rules.OVERDUE)

    def test_the_deadline_within_a_day_is_soon_and_later_is_on_time(self):
        self.assertEqual(self.state(at(15, 9), at(16, 12)), rules.SOON)  # exactly now: not overdue
        self.assertEqual(self.state(at(15, 9), at(17, 12)), rules.SOON)  # exactly 24 hours: still soon
        self.assertEqual(self.state(at(15, 9), at(17, 12, 1)), rules.ON_TIME)

    def test_an_order_without_a_deadline_is_soon_on_its_day_and_overdue_after(self):
        self.assertEqual(self.state(at(16, 8), at(16, 8)), rules.SOON)
        self.assertEqual(self.state(at(15, 23, 59), at(15, 23, 59)), rules.OVERDUE)

    def test_an_order_without_a_deadline_in_the_future_is_on_time(self):
        self.assertEqual(self.state(at(18, 8), at(18, 8)), rules.ON_TIME)

    def test_the_state_agrees_with_the_overdue_rule(self):
        for planned in (at(16, 11), at(16, 12), at(16, 13), at(20, 9)):
            overdue = rules.is_overdue("accepted", at(15, 9), planned, self.now)
            self.assertEqual(self.state(at(15, 9), planned) == rules.OVERDUE, overdue)


class WindowTests(SimpleTestCase):
    def test_iso_moments_with_an_offset(self):
        start, end = parse_window({"start": "2026-11-29T00:00:00+03:00", "end": "2027-01-10T00:00:00+03:00"})
        self.assertEqual(start, datetime(2026, 11, 29, tzinfo=MINSK))
        self.assertEqual(end - start, timedelta(days=42))

    def test_a_plus_turned_into_a_space_is_understood(self):
        start, _end = parse_window({"start": "2026-11-29T00:00:00 03:00", "end": "2026-12-01T00:00:00 03:00"})
        self.assertEqual(start, datetime(2026, 11, 29, tzinfo=MINSK))

    def test_a_z_is_wall_clock_time_not_an_instant(self):
        # FullCalendar works in "UTC": "…T00:00:00Z" is midnight on the wall, i.e. local midnight
        start, _end = parse_window({"start": "2026-11-29T00:00:00Z", "end": "2026-12-01T00:00:00Z"})
        self.assertEqual(start, datetime(2026, 11, 29, tzinfo=MINSK))

    def test_plain_dates_mean_local_midnight(self):
        start, end = parse_window({"start": "2026-12-01", "end": "2026-12-08"})
        self.assertEqual(start, datetime(2026, 12, 1, tzinfo=MINSK))
        self.assertEqual(end, datetime(2026, 12, 8, tzinfo=MINSK))

    def test_bad_windows_are_rejected(self):
        bad = [
            {},
            {"start": "2026-12-01"},
            {"start": "yesterday", "end": "2026-12-08"},
            {"start": "2026-12-08", "end": "2026-12-08"},
            {"start": "2026-12-08", "end": "2026-12-01"},
            {"start": "2020-01-01", "end": "2026-12-01"},
        ]
        for params in bad:
            with self.subTest(params=params), self.assertRaises(WindowError):
                parse_window(params)


class CalendarTestCase(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("owner", password="river-stone-2026")
        self.client.force_login(self.owner)
        self.ivan = Client.objects.create(phone="+375291234567", name="Иван")
        self.nameless = Client.objects.create(phone="+375447654321")
        self.site = Service.objects.create(name="Сайт", price=Decimal("1250"), estimated_duration=timedelta(days=3))
        self.free = Service.objects.create(name="Консультация", price=Decimal("20"), estimated_duration=timedelta(hours=1))
        self.now = timezone.now().replace(microsecond=0)

    def order(self, planned, accepted=None, client=None, service=None):
        """An accepted order with the planned date given by hand."""
        accepted = accepted or self.now - timedelta(days=5)
        return create_order(
            client or self.ivan,
            [OrderItemData(service or self.site, 1)],
            accepted_at=accepted,
            planned_at=planned,
        )

    @staticmethod
    def wall(moment):
        """What FullCalendar (working in "UTC") sends: the local clock time, written with a Z."""
        return timezone.localtime(moment).replace(tzinfo=None).isoformat() + "Z"

    def events(self, start=None, end=None):
        start = start or self.now - timedelta(days=30)
        end = end or self.now + timedelta(days=30)
        response = self.client.get(
            reverse("orders:calendar_events"), {"start": self.wall(start), "end": self.wall(end)}
        )
        self.assertEqual(response.status_code, 200)
        return response.json()


class EventsEndpointTests(CalendarTestCase):
    def test_login_is_required(self):
        self.client.logout()
        response = self.client.get(reverse("orders:calendar_events"), {"start": "2026-12-01", "end": "2026-12-08"})
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response["Location"])

    def test_only_accepted_orders_are_events(self):
        accepted = self.order(self.now + timedelta(days=3))
        done = self.order(self.now + timedelta(days=4))
        canceled = self.order(self.now + timedelta(days=5))
        change_status(done.pk, "completed")
        change_status(canceled.pk, "canceled")
        self.assertEqual([event["id"] for event in self.events()], [accepted.pk])

    def test_events_are_limited_to_the_period_and_sorted(self):
        late = self.order(self.now + timedelta(days=8))
        early = self.order(self.now + timedelta(days=2))
        self.order(self.now + timedelta(days=20))  # outside
        events = self.events(end=self.now + timedelta(days=10))
        self.assertEqual([event["id"] for event in events], [early.pk, late.pk])

    def test_the_period_start_is_included_and_the_end_is_not(self):
        start = self.now + timedelta(days=1)
        end = self.now + timedelta(days=2)
        first = self.order(start)
        self.order(end)
        self.assertEqual([event["id"] for event in self.events(start, end)], [first.pk])

    def test_the_state_class_and_label_of_each_event(self):
        overdue = self.order(self.now - timedelta(days=1))
        soon = self.order(self.now + timedelta(hours=5))
        later = self.order(self.now + timedelta(days=4))
        by_id = {event["id"]: event for event in self.events()}
        expected = {
            overdue.pk: ("overdue", "cal-overdue", "Просрочен"),
            soon.pk: ("soon", "cal-soon", "Скоро"),
            later.pk: ("ontime", "cal-ontime", "В срок"),
        }
        for pk, (state, css, label) in expected.items():
            with self.subTest(state=state):
                event = by_id[pk]
                self.assertEqual(event["classNames"], [css])
                self.assertEqual(event["extendedProps"]["state"], state)
                self.assertEqual(event["extendedProps"]["stateLabel"], label)

    def test_an_event_names_the_client_and_links_to_the_order(self):
        order = self.order(self.now + timedelta(days=2))
        event = self.events()[0]
        self.assertEqual(event["title"], "Иван")
        self.assertEqual(event["url"], reverse("orders:detail", args=[order.pk]))
        self.assertEqual(event["extendedProps"]["order"], f"№{order.pk}")
        tooltip = event["extendedProps"]["tooltip"]
        self.assertIn(f"Заказ №{order.pk}, Иван.", tooltip)
        self.assertIn("В срок.", tooltip)
        self.assertIn("Срок: ", tooltip)

    def test_a_client_without_a_name_is_shown_by_phone(self):
        self.order(self.now + timedelta(days=2), client=self.nameless)
        self.assertEqual(self.events()[0]["title"], "+375\u00a044\u00a0765-43-21")

    def test_a_timed_event_has_a_moment_and_is_not_all_day(self):
        self.order(self.now + timedelta(days=2))
        event = self.events()[0]
        self.assertFalse(event["allDay"])
        # wall-clock time of the application time zone, without an offset
        planned = timezone.localtime(Order.objects.get().planned_at).replace(tzinfo=None)
        self.assertEqual(event["start"], planned.isoformat())
        self.assertNotRegex(event["start"], r"(Z|[+-]\d{2}:\d{2})$")

    def test_an_order_without_a_deadline_is_an_all_day_event_on_its_day(self):
        accepted = self.now - timedelta(days=2)
        order = create_order(self.ivan, [OrderItemData(self.free, 1)], accepted_at=accepted, planned_at=accepted)
        self.assertEqual(order.planned_at, order.accepted_at)
        event = self.events()[0]
        self.assertTrue(event["allDay"])
        self.assertEqual(event["start"], timezone.localtime(accepted).date().isoformat())
        self.assertEqual(event["extendedProps"]["state"], "overdue")
        self.assertIn("Срока нет, день приёма:", event["extendedProps"]["tooltip"])

    def test_the_number_of_queries_does_not_grow_with_the_number_of_orders(self):
        self.order(self.now + timedelta(days=1))
        self.events()  # warm up: session, user

        def count():
            with CaptureQueriesContext(connection) as queries:
                self.events()
            return len(queries)

        one = count()
        for days in range(2, 8):
            self.order(self.now + timedelta(days=days), client=self.nameless)
        self.assertEqual(count(), one)

    def test_a_bad_period_gives_400_with_a_message(self):
        url = reverse("orders:calendar_events")
        for params in ({}, {"start": "x", "end": "y"}, {"start": "2026-12-08", "end": "2026-12-01"}):
            with self.subTest(params=params):
                response = self.client.get(url, params)
                self.assertEqual(response.status_code, 400)
                self.assertIn("error", response.json())

    def test_the_clock_time_does_not_depend_on_the_browser_time_zone(self):
        # an order due at 14:15 Minsk time must be at 14:15 whatever the browser's zone is
        due = datetime(2026, 12, 20, 14, 15, tzinfo=MINSK)
        self.order(due, accepted=due - timedelta(days=2))
        response = self.client.get(
            reverse("orders:calendar_events"),
            {"start": "2026-12-20T00:00:00Z", "end": "2026-12-21T00:00:00Z"},
        )
        self.assertEqual(response.json()[0]["start"], "2026-12-20T14:15:00")
        self.assertIn("Срок: 20.12.2026 14:15", response.json()[0]["extendedProps"]["tooltip"])

    def test_only_get_is_allowed(self):
        response = self.client.post(reverse("orders:calendar_events"), {"start": "2026-12-01", "end": "2026-12-08"})
        self.assertEqual(response.status_code, 405)

    def test_an_unencoded_plus_in_the_query_string_still_works(self):
        order = self.order(self.now + timedelta(days=2))
        start = (self.now - timedelta(days=1)).astimezone(MINSK)
        end = (self.now + timedelta(days=9)).astimezone(MINSK)
        url = f"{reverse('orders:calendar_events')}?start={start.isoformat()}&end={end.isoformat()}"
        self.assertEqual([event["id"] for event in self.client.get(url).json()], [order.pk])


class CalendarPageTests(CalendarTestCase):
    def get(self):
        return self.client.get(reverse("orders:calendar"))

    def test_login_is_required(self):
        self.client.logout()
        self.assertEqual(self.get().status_code, 302)

    def test_the_page_has_a_named_region_a_status_line_and_a_fallback_link(self):
        html = self.get().content.decode()
        self.assertIn('<div id="calendar" role="region" aria-label="Календарь сроков заказов">', html)
        self.assertIn('id="calendar-summary" class="cal-summary" role="status" aria-atomic="true"', html)
        self.assertIn('id="calendar-fallback"', html)
        self.assertIn("s=accepted&amp;sort=deadline", html)

    def test_the_error_message_is_an_alert_with_a_retry_button(self):
        html = self.get().content.decode()
        self.assertIn('id="calendar-error" class="alert alert-danger cal-error" role="alert" hidden', html)
        self.assertIn('id="calendar-retry"', html)

    def test_one_primary_button(self):
        self.assertEqual(self.get().content.decode().count("btn btn-primary"), 1)

    def test_the_legend_names_every_state_in_words(self):
        html = self.get().content.decode()
        for word in ("Просрочен", "Скоро", "В срок"):
            self.assertIn(f"</svg>{word}</span>" if word != "В срок" else f">{word}</span>", html)

    def test_the_config_carries_the_urls_and_translated_texts(self):
        html = self.get().content.decode()
        raw = re.search(r'<script id="calendar-config" type="application/json">(.*?)</script>', html, re.S).group(1)
        config = json.loads(raw)
        self.assertEqual(config["eventsUrl"], reverse("orders:calendar_events"))
        self.assertTrue(config["spriteUrl"].endswith("bootstrap-icons.svg"))
        self.assertEqual(config["timeZone"], "Europe/Minsk")
        self.assertEqual(config["labels"]["month"], "Месяц")
        self.assertEqual(config["states"]["overdue"], "Просрочен")

    def test_scripts_are_local(self):
        html = self.get().content.decode()
        self.assertIn("vendor/fullcalendar/index.global.min.js", html)
        self.assertIn("vendor/fullcalendar/locales/ru.global.min.js", html)
        self.assertIn("js/orders-calendar.js", html)
        self.assertNotRegex(html, r"""(?:src|href)=["']https?://""")

    def test_the_page_has_the_common_width_and_belongs_to_the_orders_section(self):
        html = self.get().content.decode()
        self.assertNotIn("page-wide", html)  # one width for every page
        self.assertRegex(html, r'class="nav-link active" href="/orders/" aria-current="true"')

    def test_no_banner_without_overdue_orders(self):
        self.order(self.now + timedelta(days=2))
        self.assertNotContains(self.get(), "cal-alert")

    def test_the_banner_counts_overdue_orders_and_links_to_them(self):
        self.order(self.now - timedelta(days=1))
        self.order(self.now - timedelta(days=2))
        self.order(self.now + timedelta(days=2))
        response = self.get()
        self.assertContains(response, "Просрочено заказов: 2.")
        self.assertContains(response, "s=overdue&amp;sort=deadline")

    def test_completed_orders_do_not_count_as_overdue_in_the_banner(self):
        order = self.order(self.now - timedelta(days=1))
        change_status(order.pk, "completed")
        self.assertNotContains(self.get(), "cal-alert")

    def test_the_list_of_orders_links_to_the_calendar(self):
        response = self.client.get(reverse("orders:index"))
        self.assertContains(response, f'href="{reverse("orders:calendar")}"')


class CalendarFilesTests(SimpleTestCase):
    def test_fullcalendar_is_stored_locally_with_its_licence_and_locale(self):
        for path in (
            "static/vendor/fullcalendar/index.global.min.js",
            "static/vendor/fullcalendar/locales/ru.global.min.js",
            "static/vendor/fullcalendar/LICENSE.md",
        ):
            with self.subTest(path=path):
                self.assertGreater(len(open(path, encoding="utf-8").read()), 100)
        self.assertIn("MIT", open("static/vendor/fullcalendar/LICENSE.md", encoding="utf-8").read())

    def test_the_script_has_no_colours_no_animation_and_builds_content_without_innerhtml(self):
        js = open("static/js/orders-calendar.js", encoding="utf-8").read()
        self.assertNotRegex(js, r"#[0-9A-Fa-f]{6}")
        self.assertNotIn("innerHTML", js)
        self.assertNotIn("animation", js)
        self.assertIn('locale: config.locale', js)
        self.assertIn("firstDay: 1", js)
        # the server sends wall-clock times of the application time zone: nothing is converted
        self.assertIn('timeZone: "UTC"', js)
        self.assertIn("now: appNow", js)

    def test_the_script_never_claims_there_are_no_orders_after_a_failed_load(self):
        js = open("static/js/orders-calendar.js", encoding="utf-8").read()
        self.assertIn("loadFailed = true", js)
        self.assertRegex(js, r"if \(loadFailed\) \{\s*return;")

    def test_every_state_has_a_colour_pair_in_the_stylesheets(self):
        css = open("static/css/app.css", encoding="utf-8").read()
        theme = open("static/css/theme.css", encoding="utf-8").read()
        for state in ("overdue", "soon", "ontime"):
            self.assertIn(f".fc-event.cal-{state}", css)
        for token in ("--se-overdue-bg", "--se-overdue-fg", "--se-soon-bg", "--se-soon-fg"):
            self.assertIn(token, theme)

    def test_the_calendar_styles_keep_focus_and_target_size(self):
        css = open("static/css/app.css", encoding="utf-8").read()
        self.assertIn(".fc .fc-button:focus-visible", css)
        self.assertRegex(css, r"\.fc \.fc-button \{[^}]*min-height: 2\.25rem")
        self.assertRegex(css, r"\.fc-day-other \.fc-daygrid-day-top \{ opacity: 1; \}")
