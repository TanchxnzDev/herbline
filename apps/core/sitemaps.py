"""
sitemap.xml ให้ Google รู้จักทุกหน้าของเว็บใหม่ (ช่วยตอนย้ายจากเว็บเดิม)
ใส่เฉพาะหน้าสาธารณะที่เผยแพร่แล้ว ไม่มีหน้าหลังบ้าน/สมาชิก/ตะกร้า
"""
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.sitemaps import Sitemap
from django.urls import reverse
from django.utils import timezone

from apps.catalog.models import Category, Product
from apps.content.models import Article, Page


class _Base(Sitemap):
    # ใช้ scheme เดียวกับ SITE_URL (production = https) ไม่ขึ้นกับว่า Nginx ส่งต่อมาแบบไหน
    @property
    def protocol(self):
        return urlsplit(settings.SITE_URL).scheme or "https"


class StaticSitemap(_Base):
    changefreq = "weekly"

    def items(self):
        return ["core:home", "catalog:list", "content:articles", "content:reviews",
                "content:research", "content:awards", "content:contact"]

    def location(self, item):
        return reverse(item)


class CategorySitemap(_Base):
    changefreq = "weekly"

    def items(self):
        return Category.objects.filter(is_active=True).only("slug", "updated_at").order_by("sort_order", "id")

    def lastmod(self, obj):
        return obj.updated_at


class ProductSitemap(_Base):
    changefreq = "weekly"
    priority = 0.8

    def items(self):
        return (Product.objects.filter(is_active=True, category__is_active=True)
                .only("slug", "updated_at").order_by("sort_order", "id"))

    def lastmod(self, obj):
        return obj.updated_at


class PageSitemap(_Base):
    changefreq = "monthly"

    def items(self):
        return Page.objects.filter(is_published=True).only("slug", "updated_at").order_by("id")

    def lastmod(self, obj):
        return obj.updated_at


class ArticleSitemap(_Base):
    changefreq = "monthly"

    def items(self):
        return (Article.objects.filter(is_published=True, published_at__lte=timezone.now())
                .only("slug", "updated_at").order_by("-published_at", "-id"))

    def lastmod(self, obj):
        return obj.updated_at


SITEMAPS = {
    "static": StaticSitemap,
    "categories": CategorySitemap,
    "products": ProductSitemap,
    "pages": PageSitemap,
    "articles": ArticleSitemap,
}
