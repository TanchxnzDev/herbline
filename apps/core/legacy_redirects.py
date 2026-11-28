"""
Redirect URL เดิมของเว็บ RECRUSS ไปหน้าใหม่ (301) เพื่อไม่ให้ลิงก์เก่า/ผลค้นหา Google เสีย
"""
import re

from django.http import Http404, HttpResponsePermanentRedirect
from django.urls import reverse

from apps.catalog.models import Category, Product
from apps.content.models import Article

# หน้า .html เดิม -> ชื่อ url ใหม่ (name, kwargs)
HTML_PAGES: dict[str, tuple[str, dict]] = {
    "about": ("content:page", {"slug": "about"}),
    "product": ("catalog:list", {}),
    "research": ("content:research", {}),
    "review": ("content:reviews", {}),
    "award": ("content:awards", {}),
    "factory": ("content:page", {"slug": "factory"}),
    "contact": ("content:contact", {}),
    "affilation": ("content:page", {"slug": "affiliate"}),
    "ทฤษฎีเวชศาสตร์สมุฎฐาน": ("content:page", {"slug": "theory"}),
    "memberlogin": ("members:login", {}),
}


def legacy_html(request, name: str):
    target = HTML_PAGES.get(name.lower())
    if target is None:
        raise Http404
    return HttpResponsePermanentRedirect(reverse(target[0], kwargs=target[1]))


def legacy_query_path(request, rest: str):
    """URL แบบ /pro=nname=tht_shop&...&prodid=123 หรือ ...&sqcate=2"""
    if m := re.search(r"prodid=(\d+)", rest):
        slug = Product.objects.filter(legacy_id=int(m.group(1)), is_active=True).values_list("slug", flat=True).first()
        if slug:
            return HttpResponsePermanentRedirect(reverse("catalog:product", kwargs={"slug": slug}))
    if m := re.search(r"sqcate=(\d+)", rest):
        slug = Category.objects.filter(legacy_id=int(m.group(1))).values_list("slug", flat=True).first()
        if slug:
            return HttpResponsePermanentRedirect(reverse("catalog:category", kwargs={"slug": slug}))
    if "tht_autopage" in rest:
        return HttpResponsePermanentRedirect(reverse("content:articles"))
    if "tht_shop" in rest:
        return HttpResponsePermanentRedirect(reverse("catalog:list"))
    raise Http404


def legacy_news(request, nid: str):
    """ข่าวเดิม /news12.ap -> /news/<slug>/ (ข่าวที่ไม่ได้ย้ายมา ไปหน้ารวมข่าว)"""
    slug = Article.objects.published().filter(legacy_id=nid).values_list("slug", flat=True).first()
    if slug:
        return HttpResponsePermanentRedirect(reverse("content:article", kwargs={"slug": slug}))
    return HttpResponsePermanentRedirect(reverse("content:articles"))
