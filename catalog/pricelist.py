"""PDF price list: the active services with their price and duration.

One document, one template. The look follows docs/design.md (section 10): Fira Sans, the colours
of the interface, amounts right-aligned in tabular figures, sentence case, no decoration.

reportlab is pure Python, so nothing but ``pip install`` is needed on Windows.
"""

from dataclasses import dataclass
from datetime import date
from io import BytesIO
from xml.sax.saxutils import escape

from django.conf import settings
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import get_language
from django.utils.translation import gettext as _
from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import BaseDocTemplate, Frame, PageTemplate, Paragraph, Spacer, Table, TableStyle

from core.templatetags.ui import duration, money

# Colours of the design system (docs/design.md, section 3).
PRIMARY = HexColor("#1E40AF")
TEXT = HexColor("#0F172A")
TEXT_MUTED = HexColor("#475569")
BORDER = HexColor("#DBEAFE")

# Fira Sans with tabular digits (built by scripts/make_pdf_fonts.py from the original files).
FONT_REGULAR = "FiraSansTnum"
FONT_SEMIBOLD = "FiraSansTnum-SemiBold"
_FONT_FILES = {
    FONT_REGULAR: "FiraSansTnum-Regular.ttf",
    FONT_SEMIBOLD: "FiraSansTnum-SemiBold.ttf",
}

PAGE_SIZE = A4
MARGIN_X = 20 * mm
MARGIN_TOP = 22 * mm
MARGIN_BOTTOM = 22 * mm
CELL_PAD_X = 8  # points between two columns
MIN_FIXED_COLUMN = 30 * mm


@dataclass(frozen=True)
class PriceListRow:
    name: str
    duration: str
    price: str


def register_fonts() -> None:
    """Register the fonts once per process (reportlab keeps a global registry)."""
    registered = set(pdfmetrics.getRegisteredFontNames())
    folder = settings.BASE_DIR / "static" / "fonts" / "pdf"
    for name, filename in _FONT_FILES.items():
        if name not in registered:
            pdfmetrics.registerFont(TTFont(name, str(folder / filename)))


def price_list_rows(services) -> list[PriceListRow]:
    """Rows of the table, texts formatted like in the interface (``money`` and ``duration``)."""
    return [
        PriceListRow(
            name=service.name,
            duration=duration(service.estimated_duration),
            price=money(service.price),
        )
        for service in services
    ]


def _styles() -> dict[str, ParagraphStyle]:
    base = {"fontName": FONT_REGULAR, "textColor": TEXT, "fontSize": 11, "leading": 14.5}
    return {
        "title": ParagraphStyle(
            "title", fontName=FONT_SEMIBOLD, fontSize=26, leading=30, textColor=PRIMARY
        ),
        "meta": ParagraphStyle("meta", fontName=FONT_REGULAR, fontSize=11, leading=15, textColor=TEXT_MUTED),
        "head": ParagraphStyle("head", fontName=FONT_SEMIBOLD, fontSize=10, leading=13, textColor=TEXT_MUTED),
        "head_num": ParagraphStyle(
            "head_num", fontName=FONT_SEMIBOLD, fontSize=10, leading=13, textColor=TEXT_MUTED, alignment=TA_RIGHT
        ),
        "cell": ParagraphStyle("cell", **base),
        "cell_num": ParagraphStyle("cell_num", alignment=TA_RIGHT, **base),
        "cell_empty": ParagraphStyle("cell_empty", alignment=TA_RIGHT, **{**base, "textColor": TEXT_MUTED}),
    }


def _text_width(text: str, font: str, size: float) -> float:
    return pdfmetrics.stringWidth(text, font, size)


def _fixed_column_width(header: str, texts: list[str]) -> float:
    """A column of amounts or durations never wraps: as wide as its widest text, but not narrower
    than a minimum, so that a page with short values still looks like a table."""
    widest = max(
        [_text_width(header, FONT_SEMIBOLD, 10)] + [_text_width(text, FONT_REGULAR, 11) for text in texts]
    )
    return max(MIN_FIXED_COLUMN, widest + CELL_PAD_X)


def _table(rows: list[PriceListRow], show_duration: bool, content_width: float) -> Table:
    styles = _styles()
    head_labels = [_("Название")] + ([_("Длительность")] if show_duration else []) + [_("Цена")]
    head_styles = [styles["head"]] + ([styles["head_num"]] if show_duration else []) + [styles["head_num"]]

    price_width = _fixed_column_width(_("Цена"), [row.price for row in rows])
    widths = [None, price_width]
    if show_duration:
        duration_width = _fixed_column_width(_("Длительность"), [row.duration for row in rows])
        widths = [None, duration_width, price_width]
    widths[0] = content_width - sum(widths[1:])

    data = [[Paragraph(label, style) for label, style in zip(head_labels, head_styles)]]
    for row in rows:
        cells = [Paragraph(escape(row.name), styles["cell"])]
        if show_duration:
            empty = row.duration == "—"
            cells.append(Paragraph(row.duration, styles["cell_empty" if empty else "cell_num"]))
        cells.append(Paragraph(row.price, styles["cell_num"]))
        data.append(cells)

    table = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-2, -1), CELL_PAD_X),
                ("RIGHTPADDING", (-1, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                # The one accent: a rule under the column heads in the primary colour.
                ("LINEBELOW", (0, 0), (-1, 0), 1, PRIMARY),
                ("LINEBELOW", (0, 1), (-1, -1), 0.5, BORDER),
            ]
        )
    )
    return table


class _NumberedCanvas(Canvas):
    """A canvas that knows the number of pages, so that the footer can say "Страница 2 из 3"."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_pages: list[dict] = []

    def showPage(self):
        self._saved_pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved_pages)
        for state in self._saved_pages:
            self.__dict__.update(state)
            if total > 1:  # one page needs no number
                self._draw_footer(total)
            super().showPage()
        super().save()

    def _draw_footer(self, total: int) -> None:
        self.setFont(FONT_REGULAR, 9)
        self.setFillColor(TEXT_MUTED)
        text = _("Страница %(number)d из %(total)d") % {"number": self._pageNumber, "total": total}
        self.drawRightString(PAGE_SIZE[0] - MARGIN_X, 12 * mm, text)


def render_price_list(services, generated_on: date | None = None) -> bytes:
    """The PDF (as bytes) of the given services, in the given order."""
    register_fonts()
    generated_on = generated_on or timezone.localdate()
    rows = price_list_rows(services)
    show_duration = any(row.duration != "—" for row in rows)
    title = _("Прайс-лист")
    updated = _("Актуален на %(date)s г.") % {"date": date_format(generated_on, "j E Y")}

    buffer = BytesIO()
    doc = BaseDocTemplate(
        buffer,
        pagesize=PAGE_SIZE,
        leftMargin=MARGIN_X,
        rightMargin=MARGIN_X,
        topMargin=MARGIN_TOP,
        bottomMargin=MARGIN_BOTTOM,
        title=title,
        author="",
        subject=updated,
        creator=_("Учёт заказов самозанятого"),
        lang=get_language() or settings.LANGUAGE_CODE,
        displayDocTitle=True,
    )
    # A frame without inner padding: the table and the footer share the same left and right edges.
    frame = Frame(
        MARGIN_X,
        MARGIN_BOTTOM,
        PAGE_SIZE[0] - 2 * MARGIN_X,
        PAGE_SIZE[1] - MARGIN_TOP - MARGIN_BOTTOM,
        leftPadding=0,
        rightPadding=0,
        topPadding=0,
        bottomPadding=0,
        id="body",
    )
    doc.addPageTemplates([PageTemplate(id="main", frames=[frame])])
    styles = _styles()
    content_width = PAGE_SIZE[0] - 2 * MARGIN_X
    story = [
        Paragraph(escape(title), styles["title"]),
        Spacer(1, 3),
        Paragraph(escape(updated), styles["meta"]),
        Spacer(1, 22),
        _table(rows, show_duration, content_width),
    ]
    doc.build(story, canvasmaker=_NumberedCanvas)
    return buffer.getvalue()

