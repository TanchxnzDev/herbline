"""ทดสอบประวัติสต็อก: ทุกการเปลี่ยนยอดมีบันทึก, รับเข้า, ปรับยอด, แจ้งเตือนใกล้หมด"""
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.catalog.models import Category, Product, StockMovement
from apps.catalog.services import stock_service
from apps.orders.models import Order, OrderItem
from apps.orders.services import order_admin_service, order_service

User = get_user_model()
R = StockMovement.Reason
ORDER_FIELDS = dict(
    payment_method="promptpay", full_name="ลูกค้า ทดสอบ", phone="0800000000", email="c@example.com",
    address_line="1", subdistrict="a", district="b", province="นนทบุรี", postcode="11120",
)
CHECKOUT_DATA = {
    "full_name": "สมชาย ใจดี", "phone": "081-234-5678", "email": "buyer@example.com",
    "address_line": "99/1", "province": "กรุงเทพมหานคร", "district": "วัฒนา", "subdistrict": "คลองเตยเหนือ",
    "postcode": "10110", "payment_method": "promptpay",
}


def staff(role="ผู้ดูแลระบบ", username="staff", email=""):
    u = User.objects.create_user(username, password="x", is_staff=True, email=email)
    u.groups.add(Group.objects.get(name=role))
    return u


class Base(TestCase):
    def setUp(self):
        self.cat = Category.objects.create(name="c", slug="c")
        self.p = Product.objects.create(category=self.cat, name="BELAX", slug="belax", price=Decimal("100"),
                                        stock=10, track_stock=True, low_stock_level=3)
        self.free = Product.objects.create(category=self.cat, name="FREE", slug="free", price=Decimal("50"))

    def latest(self, product=None):
        return StockMovement.objects.filter(product=product or self.p).first()


class StockServiceTests(Base):
    def test_move_records_balance(self):
        self.assertEqual(stock_service.move(self.p.pk, -4, reason=R.WRITE_OFF, note="แตก"), 6)
        m = self.latest()
        self.assertEqual((m.change, m.balance_after, m.reason, m.note), (-4, 6, "write_off", "แตก"))
        self.p.refresh_from_db()
        self.assertEqual(self.p.stock, 6)

    def test_cannot_go_negative(self):
        with self.assertRaises(stock_service.OutOfStockError):
            stock_service.move(self.p.pk, -11, reason=R.WRITE_OFF)
        self.assertFalse(StockMovement.objects.exists())

    def test_untracked_sale_is_ignored_but_receive_refused(self):
        self.assertEqual(stock_service.move(self.free.pk, -3, reason=R.SALE), 0)
        self.assertFalse(StockMovement.objects.exists())
        with self.assertRaises(stock_service.StockError):
            stock_service.move(self.free.pk, 5, reason=R.RECEIVE)

    def test_set_count_records_difference(self):
        stock_service.set_count(self.p.pk, 8, user=None, note="นับสิ้นเดือน")
        m = self.latest()
        self.assertEqual((m.change, m.balance_after, m.reason), (-2, 8, "count"))
        # นับได้เท่าเดิม ไม่ต้องมีแถวใหม่
        stock_service.set_count(self.p.pk, 8, user=None)
        self.assertEqual(StockMovement.objects.count(), 1)

    def test_receive_is_all_or_nothing(self):
        with self.assertRaises(stock_service.StockError):
            stock_service.receive([(self.p.pk, 5), (self.free.pk, 5)], user=None)
        self.p.refresh_from_db()
        self.assertEqual(self.p.stock, 10)
        self.assertFalse(StockMovement.objects.exists())


@override_settings(PAYMENT_GATEWAY="mock", CELERY_TASK_ALWAYS_EAGER=True)
class OrderStockTests(Base):
    def test_checkout_and_cancel_are_logged_with_order(self):
        self.client.post(reverse("orders:cart_add"), {"product_id": self.p.pk, "quantity": 2})
        self.client.post(reverse("orders:checkout"), CHECKOUT_DATA)
        order = Order.objects.get()
        sale = self.latest()
        self.assertEqual((sale.reason, sale.change, sale.balance_after, sale.order, sale.reference),
                         ("sale", -2, 8, order, order.number))
        order_service.cancel_order(order.pk)
        back = self.latest()
        self.assertEqual((back.reason, back.change, back.balance_after), ("cancel", 2, 10))

    def test_cancel_paid_order_logged_with_staff(self):
        admin = staff()
        order = Order.objects.create(number="HB1", total=Decimal("100"), status=Order.Status.PAID, **ORDER_FIELDS)
        OrderItem.objects.create(order=order, product=self.p, product_name="x", unit_price=100, quantity=1, line_total=100)
        order_admin_service.change_status(order.pk, Order.Status.CANCELLED, user=admin)
        m = self.latest()
        self.assertEqual((m.reason, m.change, m.created_by), ("cancel", 1, admin))


@override_settings(CELERY_TASK_ALWAYS_EAGER=True, STOCK_ALERT_EMAILS=[])
class LowStockAlertTests(Base):
    def test_alert_once_when_crossing_level(self):
        staff("คลังสินค้า", "wh", email="wh@example.com")
        staff("คอนเทนต์", "writer", email="writer@example.com")
        with self.captureOnCommitCallbacks(execute=True):
            stock_service.move(self.p.pk, -6, reason=R.WRITE_OFF)  # 10 -> 4 ยังไม่ถึง
        self.assertEqual(len(mail.outbox), 0)
        with self.captureOnCommitCallbacks(execute=True):
            stock_service.move(self.p.pk, -1, reason=R.WRITE_OFF)  # 4 -> 3 ถึงเส้น
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["wh@example.com"])
        self.assertIn("BELAX เหลือ 3", mail.outbox[0].subject)
        with self.captureOnCommitCallbacks(execute=True):
            stock_service.move(self.p.pk, -1, reason=R.WRITE_OFF)  # ต่ำกว่าเส้นอยู่แล้ว ไม่ส่งซ้ำ
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(STOCK_ALERT_EMAILS=["stock@example.com"])
    def test_env_recipients_override_roles(self):
        with self.captureOnCommitCallbacks(execute=True):
            stock_service.move(self.p.pk, -8, reason=R.WRITE_OFF)
        self.assertEqual(mail.outbox[0].to, ["stock@example.com"])


class StockDashboardTests(Base):
    def setUp(self):
        super().setUp()
        self.user = staff("คลังสินค้า", "wh")
        self.client.force_login(self.user)

    def test_receive_page_merges_duplicate_rows(self):
        data = {"row-TOTAL_FORMS": "3", "row-INITIAL_FORMS": "0", "reference": "INV-77", "note": "",
                "row-0-product": self.p.pk, "row-0-quantity": "5",
                "row-1-product": self.p.pk, "row-1-quantity": "2",
                "row-2-product": "", "row-2-quantity": ""}
        resp = self.client.post(reverse("dashboard:stock_receive"), data)
        self.assertEqual(resp.status_code, 302)
        self.p.refresh_from_db()
        self.assertEqual(self.p.stock, 17)
        m = self.latest()
        self.assertEqual((m.change, m.reason, m.reference, m.created_by), (7, "receive", "INV-77", self.user))

    def test_receive_row_needs_quantity_and_untracked_not_offered(self):
        resp = self.client.get(reverse("dashboard:stock_receive"))
        self.assertContains(resp, "BELAX")
        self.assertNotContains(resp, "FREE")
        resp = self.client.post(reverse("dashboard:stock_receive"), {
            "row-TOTAL_FORMS": "1", "row-INITIAL_FORMS": "0", "row-0-product": self.p.pk, "row-0-quantity": ""})
        self.assertContains(resp, "ใส่ทั้งสินค้าและจำนวน")
        self.assertFalse(StockMovement.objects.exists())

    def test_adjust_from_product_page(self):
        url = reverse("dashboard:stock_adjust", args=[self.p.pk])
        # ตัดออกต้องมีเหตุผล
        self.client.post(url, {"mode": "write_off", "quantity": "2", "note": ""})
        self.assertFalse(StockMovement.objects.exists())
        self.client.post(url, {"mode": "write_off", "quantity": "2", "note": "หมดอายุ"})
        self.assertEqual(self.latest().change, -2)
        self.client.post(url, {"mode": "count", "quantity": "5", "note": "นับใหม่"})
        self.p.refresh_from_db()
        self.assertEqual(self.p.stock, 5)
        page = self.client.get(reverse("dashboard:product_edit", args=[self.p.pk]))
        self.assertContains(page, 'form="stock-adjust"')
        self.assertContains(page, "ปรับตามยอดตรวจนับ")

    def test_product_form_cannot_change_stock_directly(self):
        admin = staff(username="admin")
        self.client.force_login(admin)
        self.client.post(reverse("dashboard:product_edit", args=[self.p.pk]), {
            "name": "BELAX", "category": self.cat.pk, "price": "100", "pv": "0", "stock": "999",
            "low_stock_level": "3", "track_stock": "on", "sort_order": "0", "slug": "belax", "is_active": "on",
        })
        self.p.refresh_from_db()
        self.assertEqual(self.p.stock, 10)

    def test_invalid_edit_form_still_renders(self):
        # เดิม: ฟอร์มไม่ผ่าน + slug ว่าง ทำให้ลิงก์ "ดูหน้าร้าน" พัง (500)
        self.client.force_login(staff(username="admin"))
        resp = self.client.post(reverse("dashboard:product_edit", args=[self.p.pk]), {"name": "", "slug": ""})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'href="/products/belax/"')

    def test_new_product_opening_stock_logged(self):
        admin = staff(username="admin")
        self.client.force_login(admin)
        self.client.post(reverse("dashboard:product_new"), {
            "name": "NEW", "category": self.cat.pk, "price": "100", "pv": "0", "stock": "12",
            "low_stock_level": "5", "track_stock": "on", "sort_order": "0", "is_active": "on",
        })
        p = Product.objects.get(name="NEW")
        self.assertEqual(p.stock, 12)
        self.assertEqual((self.latest(p).reason, self.latest(p).balance_after), ("initial", 12))

    def test_quick_edit_stock_is_a_count_and_needs_permission(self):
        data = {"ids": [self.p.pk], f"price_{self.p.pk}": "100", f"member_price_{self.p.pk}": "",
                f"pv_{self.p.pk}": "0", f"stock_{self.p.pk}": "7"}
        writer = staff("คอนเทนต์", "writer")
        self.client.force_login(writer)
        self.client.post(reverse("dashboard:product_quick_save"), data)
        self.p.refresh_from_db()
        self.assertEqual(self.p.stock, 10)  # ฝ่ายคอนเทนต์แก้ราคาได้ แต่แก้สต็อกไม่ได้

        self.client.force_login(self.user)
        self.client.post(reverse("dashboard:product_quick_save"), data)
        self.p.refresh_from_db()
        self.assertEqual(self.p.stock, 7)
        self.assertEqual((self.latest().reason, self.latest().change), ("count", -3))

    def test_history_page_and_permissions(self):
        for i in range(7):
            stock_service.move(self.p.pk, -1, reason=R.WRITE_OFF, user=self.user, note=f"n{i}")
        url = reverse("dashboard:stock")
        self.client.get(url)  # อุ่น cache สิทธิ์/session
        with self.assertNumQueries(7):  # session, user, สิทธิ์ x2, นับหน้า, ใกล้หมด, รายการ
            resp = self.client.get(url)
        self.assertContains(resp, "n6")
        self.assertContains(resp, "สินค้าใกล้หมด")  # 10 - 7 = 3 ถึงระดับแจ้งเตือน
        writer = staff("คอนเทนต์", "writer")
        self.client.force_login(writer)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.get(reverse("dashboard:stock_receive")).status_code, 403)
