from django.conf import settings
from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_GET

from apps.catalog.selectors import product_selector
from apps.content.selectors import content_selector


def home(request):
    featured = product_selector.list_featured_products(limit=10)
    return render(
        request,
        "core/home.html",
        {
            "categories": product_selector.list_categories_with_cover(),
            "featured": featured,
            "hero_product": next((p for p in featured if p.image), None),
            "bestsellers": product_selector.list_bestsellers(limit=10),
            "newest": product_selector.list_newest(limit=10),
            "on_sale": product_selector.list_on_sale(limit=10),
            "articles": content_selector.list_recent_articles(limit=3),
            "free_shipping_min": settings.FREE_SHIPPING_MIN,
            "cod_fee": settings.COD_SHIPPING_FEE,
        },
    )


@require_GET
@cache_control(max_age=86400, public=True)
def robots_txt(request):
    """
    บอก search engine ว่าไม่ต้องเก็บหน้าหลังบ้าน/สมาชิก/ตะกร้า/คำสั่งซื้อ
    (หน้าเหล่านี้ต้องล็อกอินหรือเป็นของลูกค้าแต่ละคนอยู่แล้ว กันไม่ให้หลุดไปในผลค้นหา)
    """
    lines = [
        "User-agent: *",
        "Disallow: /staff/",
        "Disallow: /account/",
        "Disallow: /cart/",
        "Disallow: /checkout/",
        "Disallow: /orders/",
        "Disallow: /payments/",
        "Disallow: /address/",
        "Disallow: /r/",
        "",
        f"Sitemap: {settings.SITE_URL.rstrip('/')}/sitemap.xml",
        "",
    ]
    return HttpResponse("\n".join(lines), content_type="text/plain; charset=utf-8")


def styleguide(request):
    """รวมคอมโพเนนต์ UI ทั้งหมดไว้ดูในหน้าเดียว (เปิดเฉพาะตอน DEBUG หรือพนักงาน)"""
    if not (settings.DEBUG or request.user.is_staff):
        raise Http404
    return render(request, "core/styleguide.html")
