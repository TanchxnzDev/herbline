"""รายงานยอดขาย + ส่งออก Excel"""
from datetime import timedelta

from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone

from apps.core.decorators import staff_required

from ..selectors import export_selector, stats_selector
from .helpers import parse_date

PRESETS = {
    "today": "วันนี้", "7d": "7 วัน", "month": "เดือนนี้", "last_month": "เดือนที่แล้ว", "year": "ปีนี้",
}


def _period(request) -> tuple[stats_selector.Period, str]:
    today = timezone.localdate()
    preset = request.GET.get("p", "month")
    start, end = parse_date(request.GET.get("from")), parse_date(request.GET.get("to"))
    if start and end and start <= end:
        return stats_selector.Period(start, end), "custom"
    if preset == "today":
        return stats_selector.Period(today, today), preset
    if preset == "7d":
        return stats_selector.Period(today - timedelta(days=6), today), preset
    if preset == "last_month":
        last = today.replace(day=1) - timedelta(days=1)
        return stats_selector.Period(last.replace(day=1), last), preset
    if preset == "year":
        return stats_selector.Period(today.replace(month=1, day=1), today), preset
    return stats_selector.this_month(), "month"


@staff_required("dashboard.view_reports")
def report(request):
    period, preset = _period(request)
    current = stats_selector.summary(period)
    previous = stats_selector.summary(period.previous())
    daily = stats_selector.daily_sales(period)
    return render(request, "dashboard/reports/index.html", {
        "period": period, "preset": preset, "presets": PRESETS,
        "s": current,
        "change": {
            "revenue": stats_selector.change_percent(current["revenue"], previous["revenue"]),
            "orders": stats_selector.change_percent(current["orders"], previous["orders"]),
        },
        "chart_data": {
            "labels": [d["day"].strftime("%d/%m") for d in daily],
            "revenue": [float(d["revenue"]) for d in daily],
        },
        "top_products": stats_selector.top_products(period),
        "categories": stats_selector.sales_by_category(period),
        "customers": stats_selector.top_customers(period),
        "referrers": stats_selector.top_referrers(period),
    })


@staff_required("dashboard.export_data")
def export(request, what: str):
    period, _ = _period(request)
    builders = {
        "orders": export_selector.orders_workbook,
        "items": export_selector.items_workbook,
        "products": export_selector.products_workbook,
        "members": export_selector.members_workbook,
    }
    if what not in builders:
        return HttpResponse(status=404)
    data = builders[what](period)
    response = HttpResponse(
        data, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response["Content-Disposition"] = f'attachment; filename="herbline-{what}-{period.start:%Y%m%d}-{period.end:%Y%m%d}.xlsx"'
    return response
