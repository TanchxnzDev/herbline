from datetime import date

from django.core.paginator import Paginator


def paginate(request, qs, per_page: int = 30):
    return Paginator(qs, per_page).get_page(request.GET.get("page"))


def parse_date(value: str | None) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def selected_ids(request) -> list[int]:
    out = []
    for v in request.POST.getlist("ids"):
        try:
            out.append(int(v))
        except ValueError:
            continue
    return out
