from django.shortcuts import render

from apps.core.decorators import staff_required

from ..selectors import stats_selector


@staff_required()
def overview(request):
    data = stats_selector.overview()
    chart = {
        "labels": [d["day"].strftime("%d/%m") for d in data["chart"]],
        "revenue": [float(d["revenue"]) for d in data["chart"]],
        "orders": [d["orders"] for d in data["chart"]],
    }
    month_change = stats_selector.change_percent(data["month"]["revenue"], data["month_prev"]["revenue"])
    return render(request, "dashboard/overview.html", {**data, "chart_data": chart, "month_change": month_change})
