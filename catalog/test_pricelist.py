import re
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone
from pypdf import PdfReader
from reportlab.pdfbase import pdfmetrics

from . import pricelist
from .models import Service

User = get_user_model()
NBSP = "\u00a0"


def make_service(name, price="100", duration=timedelta(0), active=True):
    return Service(name=name, price=Decimal(price), estimated_duration=duration, is_active=active)


def pdf_text(content: bytes) -> str:
    """All the text of a PDF, with non-breaking spaces turned into ordinary ones."""
    reader = PdfReader(BytesIO(content))
    return "\n".join(page.extract_text() for page in reader.pages).replace(NBSP, " ")


def page_count(content: bytes) -> int:
    return len(re.findall(rb"/Type /Page\b", content))


class FontTests(SimpleTestCase):
    def test_font_files_exist_and_registration_can_repeat(self):
        pricelist.register_fonts()
        pricelist.register_fonts()
        names = pdfmetrics.getRegisteredFontNames()
        self.assertIn(pricelist.FONT_REGULAR, names)
        self.assertIn(pricelist.FONT_SEMIBOLD, names)

    def test_digits_are_tabular(self):
        # docs/design.md, section 4: amounts in tabular figures, so that the columns line up.
        pricelist.register_fonts()
        for font in (pricelist.FONT_REGULAR, pricelist.FONT_SEMIBOLD):
            widths = {pdfmetrics.stringWidth(digit, font, 100) for digit in "0123456789"}
            self.assertEqual(len(widths), 1, font)

    def test_cyrillic_and_the_signs_of_the_table_are_in_the_font(self):
        pricelist.register_fonts()
        for font_name in (pricelist.FONT_REGULAR, pricelist.FONT_SEMIBOLD):
            font = pdfmetrics.getFont(font_name)
            for char in "АЯаяЁё—" + NBSP + "Br,":
                self.assertIn(ord(char), font.face.charToGlyph, f"{font_name}: {char!r}")


class RowsTests(TestCase):
    def test_texts_are_formatted_like_in_the_interface(self):
        rows = pricelist.price_list_rows(
            [
                make_service("Логотип", "1250", timedelta(days=1, hours=2)),
                make_service("Правка", "0", timedelta(0)),
            ]
        )
        self.assertEqual(rows[0].name, "Логотип")
        self.assertEqual(rows[0].price, f"1{NBSP}250,00{NBSP}Br")
        self.assertEqual(rows[0].duration, f"1{NBSP}д 2{NBSP}ч")
        self.assertEqual(rows[1].price, f"0,00{NBSP}Br")
        self.assertEqual(rows[1].duration, "—")

    def test_order_is_kept(self):
        rows = pricelist.price_list_rows([make_service("Б"), make_service("А")])
        self.assertEqual([row.name for row in rows], ["Б", "А"])


class RenderTests(TestCase):
    def test_result_is_a_pdf(self):
        content = pricelist.render_price_list([make_service("Логотип")], date(2026, 12, 18))
        self.assertTrue(content.startswith(b"%PDF-"))
        self.assertTrue(content.rstrip().endswith(b"%%EOF"))
        self.assertEqual(page_count(content), 1)

    def test_many_services_continue_on_the_next_page(self):
        services = [make_service(f"Услуга {number}") for number in range(120)]
        content = pricelist.render_price_list(services, date(2026, 12, 18))
        self.assertGreater(page_count(content), 1)

    def test_a_list_without_services_still_renders(self):
        content = pricelist.render_price_list([], date(2026, 12, 18))
        self.assertTrue(content.startswith(b"%PDF-"))

    def test_header_date_and_rows(self):
        content = pricelist.render_price_list(
            [make_service("Логотип", "150.5", timedelta(days=2, hours=3))], date(2026, 12, 18)
        )
        text = pdf_text(content)
        self.assertIn("Прайс-лист", text)
        self.assertIn("Актуален на 18 декабря 2026 г.", text)
        for expected in ("Название", "Длительность", "Цена", "Логотип", "2 д 3 ч", "150,50 Br"):
            self.assertIn(expected, text)

    def test_pdf_has_title_and_language(self):
        reader = PdfReader(BytesIO(pricelist.render_price_list([make_service("Логотип")], date(2026, 12, 18))))
        self.assertEqual(reader.metadata.title, "Прайс-лист")
        self.assertEqual(reader.trailer["/Root"]["/Lang"], "ru")

    def test_markup_in_a_name_is_printed_as_text(self):
        content = pricelist.render_price_list([make_service("Баннер <b>A&B</b>")], date(2026, 12, 18))
        self.assertIn("Баннер <b>A&B</b>", pdf_text(content))

    def test_a_very_long_name_wraps_and_keeps_the_price_on_one_line(self):
        name = "Разработка " + "очень длинного названия " * 12
        content = pricelist.render_price_list([make_service(name, "99999999.99")], date(2026, 12, 18))
        text = pdf_text(content)
        self.assertIn("99 999 999,99 Br", text)
        self.assertEqual(page_count(content), 1)

    def test_duration_column_is_left_out_when_no_service_has_one(self):
        content = pricelist.render_price_list(
            [make_service("Логотип"), make_service("Визитка", "30")], date(2026, 12, 18)
        )
        text = pdf_text(content)
        self.assertNotIn("Длительность", text)
        self.assertIn("Цена", text)

    def test_service_without_duration_gets_a_dash_when_others_have_one(self):
        content = pricelist.render_price_list(
            [make_service("Логотип", duration=timedelta(hours=2)), make_service("Правка")], date(2026, 12, 18)
        )
        self.assertIn("—", pdf_text(content))

    def test_page_numbers_only_when_there_are_several_pages(self):
        one = pdf_text(pricelist.render_price_list([make_service("Логотип")], date(2026, 12, 18)))
        self.assertNotIn("Страница", one)
        many = pricelist.render_price_list([make_service(f"Услуга {n}") for n in range(120)], date(2026, 12, 18))
        text = pdf_text(many)
        self.assertIn(f"Страница 1 из {page_count(many)}", text)
        self.assertIn(f"Страница {page_count(many)} из {page_count(many)}", text)

    def test_column_heads_repeat_on_every_page(self):
        many = pricelist.render_price_list([make_service(f"Услуга {n}") for n in range(120)], date(2026, 12, 18))
        reader = PdfReader(BytesIO(many))
        for page in reader.pages:
            self.assertIn("Название", page.extract_text())


class PriceListViewTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("owner", password="river-stone-2026")
        self.client.force_login(self.owner)
        self.url = reverse("catalog:price_list")

    def test_url(self):
        self.assertEqual(self.url, "/services/price-list.pdf")

    def test_login_is_required(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response["Location"])

    def test_only_get_is_allowed(self):
        self.assertEqual(self.client.post(self.url).status_code, 405)

    def test_download_is_a_pdf_attachment_named_after_the_day(self):
        Service.objects.create(name="Логотип", price=Decimal("150"), estimated_duration=timedelta(hours=1))
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        disposition = response["Content-Disposition"]
        self.assertTrue(disposition.startswith("attachment;"), disposition)
        self.assertIn(f"-{timezone.localdate():%Y-%m-%d}.pdf", disposition.replace("%2D", "-"))
        self.assertTrue(response.content.startswith(b"%PDF-"))

    def test_page_is_not_cached(self):
        Service.objects.create(name="Логотип", price=Decimal("150"), estimated_duration=timedelta(hours=1))
        self.assertIn("no-store", self.client.get(self.url)["Cache-Control"])

    def test_only_active_services_by_name_ignoring_case(self):
        Service.objects.create(name="яблоко", price=Decimal("1"), estimated_duration=timedelta(hours=1))
        Service.objects.create(name="Баннер", price=Decimal("2"), estimated_duration=timedelta(hours=1))
        Service.objects.create(name="арка", price=Decimal("3"), estimated_duration=timedelta(hours=1))
        Service.objects.create(name="Скрытая", price=Decimal("4"), is_active=False, estimated_duration=timedelta(hours=1))
        with mock.patch("catalog.views.render_price_list", return_value=b"%PDF-stub") as render:
            response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([service.name for service in render.call_args.args[0]], ["арка", "Баннер", "яблоко"])

    def test_inactive_service_is_not_in_the_document(self):
        Service.objects.create(name="Логотип", price=Decimal("150"), estimated_duration=timedelta(hours=1))
        Service.objects.create(name="Скрытая услуга", price=Decimal("4"), is_active=False, estimated_duration=timedelta(hours=1))
        text = pdf_text(self.client.get(self.url).content)
        self.assertIn("Логотип", text)
        self.assertNotIn("Скрытая услуга", text)

    def test_no_active_services_leads_back_to_the_list_with_a_reason(self):
        Service.objects.create(name="Скрытая", price=Decimal("4"), is_active=False, estimated_duration=timedelta(hours=1))
        response = self.client.get(self.url)
        self.assertRedirects(response, reverse("catalog:list"))
        self.assertIn("нет активных услуг", " ".join(str(m) for m in get_messages(response.wsgi_request)))

    def test_no_services_at_all_leads_back_to_the_list(self):
        self.assertRedirects(self.client.get(self.url), reverse("catalog:list"))


class PriceListLinkTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("owner", password="river-stone-2026")
        self.client.force_login(self.owner)
        self.url = reverse("catalog:price_list")

    def test_link_is_shown_when_there_is_an_active_service(self):
        Service.objects.create(name="Логотип", price=Decimal("150"), estimated_duration=timedelta(hours=1))
        response = self.client.get(reverse("catalog:list"))
        self.assertContains(response, f'href="{self.url}"')
        self.assertContains(response, "Скачать прайс-лист (PDF)")

    def test_link_is_not_shown_without_services(self):
        self.assertNotContains(self.client.get(reverse("catalog:list")), self.url)

    def test_link_is_not_shown_when_all_services_are_inactive(self):
        Service.objects.create(name="Скрытая", price=Decimal("4"), is_active=False, estimated_duration=timedelta(hours=1))
        self.assertNotContains(self.client.get(reverse("catalog:list")), self.url)

    def test_link_stays_when_the_list_is_filtered_to_nothing(self):
        Service.objects.create(name="Логотип", price=Decimal("150"), estimated_duration=timedelta(hours=1))
        response = self.client.get(reverse("catalog:list"), {"q": "нет такой"})
        self.assertContains(response, f'href="{self.url}"')
