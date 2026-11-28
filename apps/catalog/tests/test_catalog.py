from decimal import Decimal
from pathlib import Path

from django.test import TestCase
from django.urls import reverse

from apps.catalog.models import Category, Product
from apps.catalog.selectors import product_selector
from apps.catalog.services.legacy_import_service import parse_listing, parse_product_page
from apps.catalog.services.product_service import OutOfStockError, adjust_stock

FIXTURES = Path(__file__).parent / "fixtures"


def make_product(category, name="BELAX บีแล็กซ์", **kw):
    defaults = {"price": Decimal("590"), "slug": f"p-{Product.objects.count() + 1}"}
    defaults.update(kw)
    return Product.objects.create(category=category, name=name, **defaults)


class ProductModelTests(TestCase):
    def setUp(self):
        self.cat = Category.objects.create(name="เสริมสุขภาพ", slug="health")

    def test_discount(self):
        p = make_product(self.cat, price=Decimal("590"), compare_at_price=Decimal("650"))
        self.assertTrue(p.is_on_sale)
        self.assertEqual(p.discount_percent, 9)

    def test_no_discount_when_compare_lower(self):
        p = make_product(self.cat, price=Decimal("590"), compare_at_price=Decimal("500"))
        self.assertFalse(p.is_on_sale)
        self.assertEqual(p.discount_percent, 0)


class StockServiceTests(TestCase):
    def setUp(self):
        self.cat = Category.objects.create(name="เสริมสุขภาพ", slug="health")

    def test_adjust_stock(self):
        p = make_product(self.cat, stock=5, track_stock=True)
        self.assertEqual(adjust_stock(p.pk, -2), 3)
        p.refresh_from_db()
        self.assertEqual(p.stock, 3)

    def test_cannot_go_negative(self):
        p = make_product(self.cat, stock=1, track_stock=True)
        with self.assertRaises(OutOfStockError):
            adjust_stock(p.pk, -2)

    def test_untracked_stock_unchanged(self):
        p = make_product(self.cat, stock=0, track_stock=False)
        self.assertEqual(adjust_stock(p.pk, -3), 0)


class SelectorTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.cat = Category.objects.create(name="เสริมสุขภาพ", slug="health")
        cls.other = Category.objects.create(name="ช่องปาก", slug="oral")
        for i in range(10):
            make_product(cls.cat, name=f"สินค้า {i}", price=Decimal(100 + i))
        make_product(cls.other, name="ยาสีฟัน", price=Decimal("90"), compare_at_price=Decimal("120"))
        make_product(cls.cat, name="ปิดขาย", is_active=False)

    def test_list_products_single_query(self):
        # รายการ + ชื่อหมวด ต้องได้ใน query เดียว (ไม่มี N+1)
        with self.assertNumQueries(1):
            names = [(p.name, p.category.name) for p in product_selector.list_products()]
        self.assertEqual(len(names), 11)

    def test_filters(self):
        self.assertEqual(product_selector.list_products(category=self.other).count(), 1)
        self.assertEqual(product_selector.list_products(on_sale=True).count(), 1)
        self.assertEqual(product_selector.list_products(query="ยาสีฟัน").count(), 1)
        prices = [p.price for p in product_selector.list_products(sort="price_desc")[:2]]
        self.assertEqual(prices, sorted(prices, reverse=True))

    def test_categories_count(self):
        with self.assertNumQueries(1):
            counts = {c.slug: c.product_count for c in product_selector.list_categories()}
        self.assertEqual(counts, {"health": 10, "oral": 1})


class ViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.cat = Category.objects.create(name="เสริมสุขภาพ", slug="health", legacy_id=1)
        cls.product = make_product(cls.cat, slug="belax", legacy_id=1720257190)

    def test_list_and_detail(self):
        self.assertContains(self.client.get(reverse("catalog:list")), "BELAX")
        self.assertContains(self.client.get(reverse("catalog:category", args=["health"])), "BELAX")
        self.assertContains(self.client.get(reverse("catalog:product", args=["belax"])), "BELAX")
        self.assertEqual(self.client.get(reverse("catalog:product", args=["nope"])).status_code, 404)

    def test_htmx_returns_partial(self):
        resp = self.client.get(reverse("catalog:list"), {"q": "BELAX"}, headers={"HX-Request": "true"})
        self.assertContains(resp, "BELAX")
        self.assertNotContains(resp, "<html")

    def test_legacy_redirects(self):
        resp = self.client.get("/pro=nname=tht_shop&nfile=prodview&cateid=1&prodid=1720257190&t=1")
        self.assertRedirects(resp, reverse("catalog:product", args=["belax"]), status_code=301)
        resp = self.client.get("/pro=nname=tht_shop&vtype=Product&nfile=show&sqcate=1&yestmp=y")
        self.assertRedirects(resp, reverse("catalog:category", args=["health"]), status_code=301)
        self.assertEqual(self.client.get("/product.html").status_code, 301)


class LegacyParserTests(TestCase):
    def test_parse_listing(self):
        items = parse_listing((FIXTURES / "legacy_listing.html").read_text(encoding="utf-8"))
        self.assertEqual(len(items), 35)
        belax = next(i for i in items if i.legacy_id == 1720257190)
        self.assertEqual(belax.name, "BELAX บีแล็กซ์")
        self.assertEqual(belax.price, Decimal("590"))
        self.assertEqual(belax.compare_at_price, Decimal("650"))

    def test_parse_product_page(self):
        page = parse_product_page((FIXTURES / "legacy_product.html").read_text(encoding="utf-8"))
        self.assertEqual(len(page.image_urls), 3)
        self.assertEqual(page.registration_no, "G 471/50")
        self.assertEqual(page.package_size, "60 แคปซูล")
        self.assertIn("ส่วนประกอบที่สำคัญ", page.description_html)
        self.assertNotIn("<font", page.description_html)
