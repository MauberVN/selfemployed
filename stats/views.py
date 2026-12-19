from django.shortcuts import render
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext as _

from . import queries
from .periods import Period, build_presets, month_end, read_period

TOP_LIMIT = 8


def _month_label(month):
    return date_format(month, "F Y").capitalize()


def _short_month_label(month):
    # Translators: a date format. Russian "дек 2026", English "Dec 2026" ("M Y").
    return date_format(month, _("b Y"))


def _bars(rows, value):
    """Rows with the width of their bar (percent of the largest value in the list)."""
    largest = max((value(row) for row in rows), default=0)
    return [(row, round(float(value(row)) / float(largest) * 100) if largest else 0) for row in rows]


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
        "period": period,
    }
    if earliest is None:
        return render(request, "stats/index.html", context)

    summary = queries.summary(period)
    first_month, last_month = period.chart_months()
    months = queries.monthly(first_month, last_month)
    chart_total = sum(m.completed_count for m in months)
    period_first = period.start.replace(day=1)
    period_last = period.end.replace(day=1)

    month_rows = [
        {
            "label": _month_label(m.month),
            "short": _short_month_label(m.month),
            "income": m.income,
            "count": m.completed_count,
            "in_period": period_first <= m.month <= period_last,
        }
        for m in months
    ]
    best = max(months, key=lambda m: m.income) if chart_total else None

    service_rows = queries.services(period)
    by_revenue = queries.top_by_revenue(service_rows, TOP_LIMIT)
    by_orders = queries.top_by_orders(service_rows, TOP_LIMIT)

    context.update(
        {
            "summary": summary,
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
                    "best_label": _month_label(best.month),
                    "best_income": best.income,
                }
                if best
                else None
            ),
            "revenue_rows": _bars(by_revenue, lambda r: r.revenue),
            "orders_rows": _bars(by_orders, lambda r: r.orders_count),
            "services_total": len(service_rows),
            "top_limit": TOP_LIMIT,
        }
    )
    return render(request, "stats/index.html", context)
