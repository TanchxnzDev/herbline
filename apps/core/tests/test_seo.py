"""ทดสอบ SEO: sitemap, robots.txt, meta แชร์ลิงก์, JSON-LD และ redirect ข่าวจากเว็บเดิม"""
import json
import re
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.catalog.models import Category, Product
from apps.content.models import Article, Page

User = get_user_model()


@override_settings(SITE_URL="https://www.herblinebloom.com")
class SeoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cat = Category.objects.create(name="เสริมสุขภาพ", slug="health")
        hidden_cat = Category.objects.create(name="ซ่อน", slug="hidden", is_active=False)
        cls.product = Product.objects.create(
            category=cat, name='BELAX </script><b>', slug="belax", price=Decimal("590"), sku="BX-1",
            short_description="ช่วยผ่อนคลาย",
        )
        Product.objects.create(category=cat, name="ปิดขาย", slug="off", price=1, is_active=False)
        Product.objects.create(category=hidden_cat, name="หมวดซ่อน", slug="in-hidden", price=1)
        cls.article = Article.objects.create(title="ข่าวใหม่", slug="news-12", legacy_id="12", excerpt="สรุป")
        Article.objects.create(title="ร่าง", slug="draft", is_published=False)
        Page.objects.create(title="เกี่ยวกับเรา", slug="about")

    def setUp(self):
        cache.clear()  # sitemap ถูก cache ไว้ 1 ชั่วโมง ล้างก่อนทุกเทสต์

    def test_sitemap_lists_only_public_pages(self):
        with self.assertNumQueries(8):  # นับ+ดึง อย่างละ 1 ต่อ sitemap (คงที่ ไม่ขึ้นกับจำนวนสินค้า)
            resp = self.client.get("/sitemap.xml")
        self.assertEqual(resp.status_code, 200)
        locs = re.findall(r"<loc>([^<]+)</loc>", resp.content.decode())
        self.assertIn("https://testserver/products/belax/", locs)  # scheme ตาม SITE_URL
        self.assertIn("https://testserver/news/news-12/", locs)
        self.assertIn("https://testserver/about/", locs)
        joined = " ".join(locs)
        for hidden in ("/products/off/", "/products/in-hidden/", "/news/draft/", "/products/c/hidden/", "/staff/"):
            self.assertNotIn(hidden, joined)

    def test_robots(self):
        resp = self.client.get("/robots.txt")
        body = resp.content.decode()
        self.assertEqual(resp["Content-Type"], "text/plain; charset=utf-8")
        self.assertIn("Disallow: /staff/", body)
        self.assertIn("Disallow: /account/", body)
        self.assertIn("Sitemap: https://www.herblinebloom.com/sitemap.xml", body)

    def test_product_meta_and_jsonld(self):
        resp = self.client.get(self.product.get_absolute_url() + "?utm_source=line")
        html = resp.content.decode()
        # canonical ตัด query string ออก ใช้โดเมนจริงจาก SITE_URL
        self.assertIn('<link rel="canonical" href="https://www.herblinebloom.com/products/belax/">', html)
        self.assertIn('<meta property="og:type" content="product">', html)
        raw = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S).group(1)
        self.assertNotIn("</script>", raw)  # ชื่อสินค้าที่มี </script> ต้องไม่หลุดออกจากแท็ก
        data = json.loads(raw)
        self.assertEqual(data["@type"], "Product")
        self.assertEqual(data["name"], 'BELAX </script><b>')
        self.assertEqual(data["offers"]["price"], "590.00")
        self.assertEqual(data["offers"]["availability"], "https://schema.org/InStock")

    def test_out_of_stock_jsonld(self):
        Product.objects.filter(pk=self.product.pk).update(track_stock=True, stock=0)
        html = self.client.get(self.product.get_absolute_url()).content.decode()
        self.assertIn("https://schema.org/OutOfStock", html)

    def test_home_has_organization(self):
        html = self.client.get("/").content.decode()
        self.assertIn('"@type": "Organization"', html)

    def test_dashboard_is_noindex(self):
        staff = User.objects.create_user("s", password="x", is_staff=True, is_superuser=True)
        self.client.force_login(staff)
        self.assertContains(self.client.get(reverse("core:dashboard")), '<meta name="robots" content="noindex, nofollow">')
        self.assertNotContains(self.client.get("/"), 'name="robots"')

    def test_legacy_news_redirect(self):
        resp = self.client.get("/news12.ap")
        self.assertRedirects(resp, "/news/news-12/", status_code=301, fetch_redirect_response=False)
        # ข่าวที่ไม่มี/ยังไม่เผยแพร่ ไปหน้ารวมข่าว ไม่ใช่ 404
        resp = self.client.get("/news999.ap")
        self.assertRedirects(resp, "/news/", status_code=301, fetch_redirect_response=False)

    def test_future_article_not_in_sitemap(self):
        Article.objects.create(title="อนาคต", slug="future", published_at=timezone.now() + timezone.timedelta(days=1))
        self.assertNotContains(self.client.get("/sitemap.xml"), "/news/future/")
