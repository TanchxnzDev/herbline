from decimal import Decimal

from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.views.defaults import server_error

from apps.catalog.models import Category, Product, ProductImage
from apps.catalog.selectors import product_selector
from apps.content.models import Article, Award, ResearchDoc, ReviewCase, ReviewTag


class ErrorPageTests(TestCase):
    def test_404_uses_themed_template(self):
        resp = self.client.get("/no-such-page-anywhere/")
        self.assertEqual(resp.status_code, 404)
        self.assertContains(resp, "ไม่พบหน้าที่ต้องการ", status_code=404)
        self.assertContains(resp, "herbline.css", status_code=404)

    def test_500_renders_without_request_context(self):
        request = RequestFactory().get("/boom/")
        resp = server_error(request)
        self.assertEqual(resp.status_code, 500)
        self.assertIn("ระบบขัดข้องชั่วคราว", resp.content.decode("utf-8"))


@override_settings(SECURE_SSL_REDIRECT=False)
class StorefrontQueryBudgetTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cat1 = Category.objects.create(name="สมุนไพร", slug="herbs", sort_order=1)
        cat2 = Category.objects.create(name="บำรุง", slug="care", sort_order=2)
        for i in range(6):
            p = Product.objects.create(
                category=cat1 if i % 2 == 0 else cat2,
                sku=f"HL-{i}",
                name=f"สินค้า {i}",
                slug=f"prod-{i}",
                price=Decimal("390.00"),
                is_featured=(i < 4),
            )
            ProductImage.objects.create(product=p, image="products/x.jpg", sort_order=1)
        for i in range(4):
            Article.objects.create(title=f"ข่าว {i}", slug=f"news-{i}", body="เนื้อหา", is_published=True)
        tag = ReviewTag.objects.create(name="ทั่วไป", slug="general")
        for i in range(4):
            ReviewCase.objects.create(tag=tag, title=f"เคส {i}", image="reviews/x.jpg", is_published=True)
        for i in range(3):
            ResearchDoc.objects.create(title=f"วิจัย {i}", is_published=True)
            Award.objects.create(title=f"รางวัล {i}", is_published=True)

    def setUp(self):
        # เมนูหมวดบนหัวเว็บอยู่ใน cache (ดึงครั้งเดียวทุก 10 นาที) อุ่นไว้ก่อนให้นับเฉพาะ query ของหน้านั้นจริง ๆ
        product_selector.nav_menu()

    def test_home_query_count(self):
        # หมวด+รูปปก, แนะนำ, ขายดี, มาใหม่, ลดราคา, ข่าว = 6 คงที่ ไม่ขึ้นกับจำนวนสินค้า
        with self.assertNumQueries(6):
            resp = self.client.get(reverse("core:home"))
        self.assertEqual(resp.status_code, 200)

    def test_product_list_query_count(self):
        with self.assertNumQueries(3):
            resp = self.client.get(reverse("catalog:list"))
        self.assertEqual(resp.status_code, 200)

    def test_product_detail_query_count(self):
        with self.assertNumQueries(3):
            resp = self.client.get(reverse("catalog:product", kwargs={"slug": "prod-0"}))
        self.assertEqual(resp.status_code, 200)

    def test_content_pages_query_counts(self):
        with self.assertNumQueries(2):
            self.assertEqual(self.client.get(reverse("content:articles")).status_code, 200)
        with self.assertNumQueries(3):
            self.assertEqual(self.client.get(reverse("content:reviews")).status_code, 200)
        with self.assertNumQueries(1):
            self.assertEqual(self.client.get(reverse("content:research")).status_code, 200)
        with self.assertNumQueries(1):
            self.assertEqual(self.client.get(reverse("content:awards")).status_code, 200)


@override_settings(SECURE_SSL_REDIRECT=False)
class OrganicThemeTests(TestCase):
    """หน้าร้านธีม Organic: เมนูหมวดจาก cache, ค้นหาตามหมวดบนหัวเว็บ, ตะกร้าด้านข้าง, ลิงก์เครดิตเทมเพลต"""

    @classmethod
    def setUpTestData(cls):
        cls.cat = Category.objects.create(name="สมุนไพร", slug="herbs", sort_order=1)
        cls.product = Product.objects.create(category=cls.cat, name="ขมิ้นชัน", slug="turmeric", price=Decimal("120.00"))

    def test_nav_menu_counts_active_products_and_refreshes_on_save(self):
        menu = product_selector.nav_menu()
        self.assertEqual(menu["product_total"], 1)
        Product.objects.create(category=self.cat, name="ไพล", slug="plai", price=Decimal("90.00"))
        self.assertEqual(product_selector.nav_menu()["product_total"], 2)

    def test_header_search_with_category_redirects_to_category_page(self):
        resp = self.client.get(reverse("catalog:list"), {"category": "herbs", "q": "ขมิ้น"})
        self.assertRedirects(resp, reverse("catalog:category", args=["herbs"]) + "?q=%E0%B8%82%E0%B8%A1%E0%B8%B4%E0%B9%89%E0%B8%99")

    def test_header_search_ignores_bad_category_value(self):
        resp = self.client.get(reverse("catalog:list"), {"category": "../x", "q": "a"})
        self.assertEqual(resp.status_code, 200)

    def test_mini_cart_lists_items(self):
        self.client.post(reverse("orders:cart_add"), {"product_id": self.product.id, "quantity": 2})
        resp = self.client.get(reverse("orders:cart_mini"))
        self.assertContains(resp, "ขมิ้นชัน")
        self.assertContains(resp, 'id="cart-count" hx-swap-oob="true">2<', html=False)

    def test_storefront_keeps_template_credit_link(self):
        resp = self.client.get(reverse("core:home"))
        self.assertContains(resp, 'href="https://templatesjungle.com/"')
        self.assertContains(resp, "theme-organic")
