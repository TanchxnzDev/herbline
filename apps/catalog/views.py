from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import render

from .selectors import product_selector as products

PAGE_SIZE = 24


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
        {"product": product, "related": products.list_related_products(product)},
    )
