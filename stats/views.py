from datetime import date

from django.shortcuts import render
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from . import queries
from .periods import build_presets, chart_range, chart_units, default_unit, read_period, step_end

# unit: (title of the chart, title of the table, column head, choice)
UNITS = {
    "day": (gettext_lazy("Доход по дням"), gettext_lazy("Данные по дням"), gettext_lazy("День"), gettext_lazy("Дни")),
    "week": (gettext_lazy("Доход по неделям"), gettext_lazy("Данные по неделям"), gettext_lazy("Неделя"), gettext_lazy("Недели")),
    "month": (gettext_lazy("Доход по месяцам"), gettext_lazy("Данные по месяцам"), gettext_lazy("Месяц"), gettext_lazy("Месяцы")),
    "year": (gettext_lazy("Доход по годам"), gettext_lazy("Данные по годам"), gettext_lazy("Год"), gettext_lazy("Годы")),
}


def _label(start, unit):
    if unit == "day":
        return date_format(start, "SHORT_DATE_FORMAT")
    if unit == "week":
        return f'{start:%d.%m} – {date_format(step_end(start, unit), "SHORT_DATE_FORMAT")}'
    if unit == "month":
        return date_format(start, "F Y").capitalize()
    return str(start.year)


def _short_label(start, unit):
    if unit in ("day", "week"):
        return f"{start:%d.%m}"
    if unit == "month":
        # Translators: a date format. Russian "дек 2026", English "Dec 2026" ("M Y").
        return date_format(start, _("b Y"))
    return str(start.year)


def _bars(rows, value):
    """Rows with the width of their bar (percent of the largest value in the list)."""
    largest = max((value(row) for row in rows), default=0)
    return [(row, round(float(value(row)) / float(largest) * 100) if largest else 0) for row in rows]


def _field_date(value):
    """"2026-12-01" -> "01.12.2026" for the date field; anything else is shown as typed."""
    try:
        return f"{date.fromisoformat(value):%d.%m.%Y}"
    except ValueError:
        return value


def index(request):
    today = timezone.localdate()
    earliest = queries.earliest_order_date()
    presets = build_presets(today, earliest)
    default = presets[0].period  # the current month
    choice = read_period(request.GET, default)
    period = choice.period

    context = {
        "has_data": earliest is not None,
        "presets": [
            {
                "key": p.key,
                "label": p.label,
                "from": p.period.start.isoformat(),
                "to": p.period.end.isoformat(),
                "selected": not choice.has_errors and p.period == period,
            }
            for p in presets
        ],
        "choice": choice,
        "start_text": _field_date(choice.start_value),
        "end_text": _field_date(choice.end_value),
        "period": period,
    }
    if earliest is None:
        return render(request, "stats/index.html", context)

    summary = queries.summary(period)
    units = chart_units(period)
    unit = request.GET.get("g") if request.GET.get("g") in units else default_unit(period)
    first, last = chart_range(period, unit, today)
    steps = queries.monthly(first, last) if unit == "month" else queries.series(unit, first, last)
    chart_total = sum(m.completed_count for m in steps)

    month_rows = [
        {
            "label": _label(m.month, unit),
            "start": m.month.isoformat(),
            "short": _short_label(m.month, unit),
            "income": m.income,
            "count": m.completed_count,
            "in_period": m.month <= period.end and step_end(m.month, unit) >= period.start,
        }
        for m in steps
    ]
    best = max(steps, key=lambda m: m.income) if chart_total else None

    service_rows = queries.services(period)
    by_revenue = queries.top_by_revenue(service_rows)
    by_orders = queries.top_by_orders(service_rows)
    title, table_title, column, _choice = UNITS[unit]

    context.update(
        {
            "summary": summary,
            # not a single archived order in the period: the date fields turn red
            "period_empty": not (summary.accepted_count or summary.completed_count or summary.canceled_count),
            "all_time": not choice.has_errors and period == presets[-1].period,
            "total_income": queries.total_income(),
            "month_rows": month_rows,
            "has_chart_data": bool(chart_total),
            "chart_data": {
                "labels": [r["short"] for r in month_rows],
                "values": [float(r["income"]) for r in month_rows],
                "inPeriod": [r["in_period"] for r in month_rows],
                "counts": [r["count"] for r in month_rows],
            },
            "chart_summary": (
                {
                    "months": len(month_rows),
                    "best_label": _label(best.month, unit),
                    "best_income": best.income,
                }
                if best
                else None
            ),
            "revenue_rows": _bars(by_revenue, lambda r: r.revenue),
            "orders_rows": _bars(by_orders, lambda r: r.orders_count),
            "unit": unit,
            "unit_choices": [(key, UNITS[key][3]) for key in units] if len(units) > 1 else [],
            "chart_title": title,
            "table_title": table_title,
            "column_title": column,
        }
    )
    return render(request, "stats/index.html", context)
