from decimal import Decimal
from io import BytesIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from apps.catalog.models import Category, Product
from apps.content.models import Article
from apps.core.models import AuditLog
from apps.members.models import Member
from apps.members.services import member_service
from apps.orders.models import Order, OrderItem

User = get_user_model()

ORDER_FIELDS = dict(
    payment_method="promptpay", full_name="ลูกค้า ทดสอบ", phone="0800000000", email="c@example.com",
    address_line="1", subdistrict="a", district="b", province="นนทบุรี", postcode="11120",
)


def staff(role: str | None = "ผู้ดูแลระบบ", username="staff"):
    u = User.objects.create_user(username, password="x", is_staff=True)
    if role:
        u.groups.add(Group.objects.get(name=role))
    return u


class AccessTests(TestCase):
    def test_roles_created_after_migrate(self):
        self.assertEqual(
            set(Group.objects.values_list("name", flat=True)), {"ผู้ดูแลระบบ", "ฝ่ายขาย", "คลังสินค้า", "คอนเทนต์"}
        )

    def test_member_cannot_open_dashboard(self):
        m = member_service.register_member(first_name="a", last_name="b", email="", phone="0811111111", password="Herb-test-pass-9")
        self.client.force_login(m.user)
        self.assertEqual(self.client.get(reverse("dashboard:orders")).status_code, 403)
        self.assertEqual(self.client.get(reverse("core:dashboard")).status_code, 403)

    def test_content_role_cannot_see_orders_or_reports(self):
        self.client.force_login(staff("คอนเทนต์"))
        self.assertEqual(self.client.get(reverse("dashboard:orders")).status_code, 403)
        self.assertEqual(self.client.get(reverse("dashboard:reports")).status_code, 403)
        self.assertEqual(self.client.get(reverse("dashboard:content", args=["articles"])).status_code, 200)

    def test_all_pages_render_for_admin(self):
        self.client.force_login(staff())
        cat = Category.objects.create(name="c", slug="c")
        p = Product.objects.create(category=cat, name="BELAX", slug="belax", price=Decimal("590"))
        o = Order.objects.create(number="HB1", total=Decimal("590"), **ORDER_FIELDS)
        m = member_service.register_member(first_name="a", last_name="b", email="", phone="0811111111", password="Herb-test-pass-9")
        urls = [
            reverse("core:dashboard"), reverse("dashboard:orders"), reverse("dashboard:order_detail", args=[o.pk]),
            reverse("dashboard:order_print", args=[o.pk]), reverse("dashboard:products"),
            reverse("dashboard:products") + "?mode=quick", reverse("dashboard:product_edit", args=[p.pk]),
            reverse("dashboard:product_new"), reverse("dashboard:members"), reverse("dashboard:member_detail", args=[m.pk]),
            reverse("dashboard:reports"), reverse("dashboard:reports") + "?p=year", reverse("dashboard:users"),
            reverse("dashboard:user_new"), reverse("dashboard:stock"), reverse("dashboard:stock_receive"),
        ] + [reverse("dashboard:content", args=[k]) for k in ("articles", "pages", "reviews", "research", "awards")] \
          + [reverse("dashboard:content_new", args=[k]) for k in ("articles", "reviews", "research", "awards")]
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 200, url)


@override_settings(CELERY_TASK_ALWAYS_EAGER=True)
class OrderAdminTests(TestCase):
    def setUp(self):
        self.user = staff()
        self.client.force_login(self.user)
        cat = Category.objects.create(name="c", slug="c")
        self.product = Product.objects.create(category=cat, name="x", slug="x", price=Decimal("100"), stock=5, track_stock=True)
        self.order = Order.objects.create(number="HB1", total=Decimal("100"), status=Order.Status.PAID, paid_at=timezone.now(), **ORDER_FIELDS)
        OrderItem.objects.create(order=self.order, product=self.product, product_name="x", unit_price=100, quantity=2, line_total=200)

    def test_tracking_marks_shipped_and_emails(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("dashboard:order_tracking", args=[self.order.pk]),
                             {"carrier": "Kerry Express", "tracking_number": "KEX123", "notify": "on"})
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.SHIPPED)
        self.assertEqual(self.order.tracking_number, "KEX123")
        self.assertTrue(any("จัดส่ง" in m.subject for m in mail.outbox))
        self.assertTrue(AuditLog.objects.filter(action="order.tracking", target_id=str(self.order.pk)).exists())

    def test_invalid_transition_rejected(self):
        self.client.post(reverse("dashboard:order_status", args=[self.order.pk]), {"status": "pending_payment"})
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.PAID)

    def test_cancel_paid_order_restores_stock(self):
        self.client.post(reverse("dashboard:order_status", args=[self.order.pk]), {"status": "cancelled"})
        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.CANCELLED)
        self.assertEqual(self.product.stock, 7)

    def test_bulk_print(self):
        resp = self.client.post(reverse("dashboard:order_bulk"), {"ids": [self.order.pk], "action": "print"})
        self.assertContains(resp, "HB1")
        self.assertContains(resp, "window.print()")

    def test_list_filter_htmx(self):
        resp = self.client.get(reverse("dashboard:orders"), {"q": "HB1"}, headers={"HX-Request": "true"})
        self.assertContains(resp, "HB1")
        self.assertNotContains(resp, "<html")


class ProductAdminTests(TestCase):
    def setUp(self):
        self.client.force_login(staff())
        self.cat = Category.objects.create(name="c", slug="c")
        self.p1 = Product.objects.create(category=self.cat, name="A", slug="a", price=Decimal("100"))
        self.p2 = Product.objects.create(category=self.cat, name="B", slug="b", price=Decimal("200"))

    def test_quick_edit_prices(self):
        self.client.post(reverse("dashboard:product_quick_save"), {
            "ids": [self.p1.pk, self.p2.pk],
            f"price_{self.p1.pk}": "1,100.50", f"member_price_{self.p1.pk}": "990", f"pv_{self.p1.pk}": "80", f"stock_{self.p1.pk}": "3",
            f"price_{self.p2.pk}": "200", f"member_price_{self.p2.pk}": "", f"pv_{self.p2.pk}": "0", f"stock_{self.p2.pk}": "0",
        })
        self.p1.refresh_from_db()
        # p1 ไม่ได้เปิดตัดสต็อก: ช่องสต็อกไม่มีผล (การแก้สต็อกทดสอบใน catalog/tests/test_stock.py)
        self.assertEqual((self.p1.price, self.p1.member_price, self.p1.pv, self.p1.stock),
                         (Decimal("1100.50"), Decimal("990"), Decimal("80"), 0))
        self.assertEqual(AuditLog.objects.filter(action="product.quick_edit").count(), 1)  # p2 ไม่เปลี่ยน

    def test_bulk_deactivate(self):
        self.client.post(reverse("dashboard:product_bulk"), {"ids": [self.p1.pk, self.p2.pk], "action": "deactivate"})
        self.assertFalse(Product.objects.filter(is_active=True).exists())

    def test_edit_form_cleans_html(self):
        resp = self.client.post(reverse("dashboard:product_edit", args=[self.p1.pk]), {
            "name": "A ใหม่", "category": self.cat.pk, "price": "150", "pv": "10", "stock": "0", "sort_order": "0",
            "description": "<p>ดี<script>x</script></p>", "is_active": "on",
        })
        self.assertEqual(resp.status_code, 302)
        self.p1.refresh_from_db()
        self.assertEqual(self.p1.name, "A ใหม่")
        self.assertEqual(self.p1.description, "<p>ดี</p>")


class ContentAndMemberAdminTests(TestCase):
    def setUp(self):
        self.client.force_login(staff())

    def test_create_article_plain_text_becomes_paragraphs(self):
        self.client.post(reverse("dashboard:content_new", args=["articles"]), {
            "title": "ข่าวใหม่", "slug": "", "excerpt": "", "body": "ย่อหน้าแรก\n\nย่อหน้าสอง",
            "published_at": "2026-11-26T10:00", "is_published": "on",
        })
        a = Article.objects.get(title="ข่าวใหม่")
        self.assertEqual(a.body.count("<p>"), 2)
        self.assertTrue(a.slug)

    def test_suspend_member_blocks_login(self):
        m = member_service.register_member(first_name="a", last_name="b", email="", phone="0811111111", password="Herb-test-pass-9")
        self.client.post(reverse("dashboard:member_status", args=[m.pk]), {"status": "suspended"})
        m.refresh_from_db()
        self.assertEqual(m.status, Member.Status.SUSPENDED)
        self.client.logout()
        resp = self.client.post(reverse("members:login"), {"username": m.code, "password": "Herb-test-pass-9"})
        self.assertEqual(resp.status_code, 200)  # ล็อกอินไม่ผ่าน


class ReportTests(TestCase):
    def setUp(self):
        self.client.force_login(staff())
        cat = Category.objects.create(name="เสริมสุขภาพ", slug="c")
        p = Product.objects.create(category=cat, name="BELAX", slug="belax", price=Decimal("590"))
        now = timezone.now()
        for i in range(3):
            o = Order.objects.create(number=f"HB{i}", total=Decimal("590"), total_pv=Decimal("50"), status=Order.Status.PAID, paid_at=now, **ORDER_FIELDS)
            OrderItem.objects.create(order=o, product=p, product_name="BELAX", unit_price=590, quantity=1, line_total=590)
        Order.objects.create(number="HBX", total=Decimal("999"), **ORDER_FIELDS)  # ยังไม่จ่าย ไม่นับ

    def test_summary_counts_only_paid(self):
        resp = self.client.get(reverse("dashboard:reports"))
        self.assertEqual(resp.context["s"]["orders"], 3)
        self.assertEqual(resp.context["s"]["revenue"], Decimal("1770"))
        self.assertEqual(resp.context["top_products"][0]["qty"], 3)

    def test_excel_export(self):
        resp = self.client.get(reverse("dashboard:export", args=["orders"]))
        self.assertEqual(resp["Content-Type"], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        ws = load_workbook(BytesIO(resp.content)).active
        self.assertEqual(ws.max_row, 5)  # หัวตาราง + 4 คำสั่งซื้อ
        self.assertEqual(ws["A1"].value, "เลขที่")
