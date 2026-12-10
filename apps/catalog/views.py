import re

from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse

from .selectors import product_selector as products

PAGE_SIZE = 24
SLUG_RE = re.compile(r"[-a-zA-Z0-9_]+")


def _render_listing(request, *, category=None, title: str):
    sort = request.GET.get("sort", "default")
    if sort not in products.SORT_OPTIONS:
        sort = "default"
    query = request.GET.get("q", "").strip()[:100]
    qs = products.list_products(
        category=category,
        query=query,
        sort=sort,
        on_sale=request.GET.get("sale") == "1",
        bestseller=request.GET.get("best") == "1",
    )
    page = Paginator(qs, PAGE_SIZE).get_page(request.GET.get("page"))
    context = {
        "title": title,
        "category": category,
        "categories": products.list_categories(),
        "page_obj": page,
        "query": query,
        "sort": sort,
    }
    # HTMX เปลี่ยนตัวกรอง/หน้า -> ส่งเฉพาะส่วนตารางสินค้า
    template = "catalog/partials/product_results.html" if request.htmx else "catalog/product_list.html"
    return render(request, template, context)


def product_list(request):
    # ฟอร์มค้นหาบนหัวเว็บส่ง ?category=<slug> มาด้วย -> ส่งต่อไปหน้าหมวดนั้นพร้อมคำค้นเดิม
    cat_slug = request.GET.get("category", "")
    if cat_slug and SLUG_RE.fullmatch(cat_slug):
        params = request.GET.copy()
        del params["category"]
        url = reverse("catalog:category", args=[cat_slug])
        return redirect(f"{url}?{params.urlencode()}" if params else url)
    return _render_listing(request, title="ผลิตภัณฑ์ทั้งหมด")


def category_detail(request, slug: str):
    category = products.get_category(slug)
    if category is None:
        raise Http404
    return _render_listing(request, category=category, title=category.name)


def product_detail(request, slug: str):
    product = products.get_product_detail(slug)
    if product is None:
        raise Http404
    return render(
        request,
        "catalog/product_detail.html",
        {"product": product, "related": products.list_related_products(product, limit=10)},
    )
