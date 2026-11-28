from django.conf import settings
from django.http import Http404
from django.shortcuts import render

from apps.catalog.selectors import product_selector
from apps.content.selectors import content_selector



def home(request):
    return render(
        request,
        "core/home.html",
        {
            "categories": product_selector.list_categories(),
            "featured": product_selector.list_featured_products(limit=8),
            "articles": content_selector.list_recent_articles(limit=3),
        },
    )


def styleguide(request):
    """รวมคอมโพเนนต์ UI ทั้งหมดไว้ดูในหน้าเดียว (เปิดเฉพาะตอน DEBUG หรือพนักงาน)"""
    if not (settings.DEBUG or request.user.is_staff):
        raise Http404
    return render(request, "core/styleguide.html")
