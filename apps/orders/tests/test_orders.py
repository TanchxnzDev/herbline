import json
from decimal import Decimal
from unittest import mock

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.catalog.models import Category, Product
from apps.core.address_models import District, Province, SubDistrict
from apps.orders.models import Order, Payment
from apps.orders.payments.base import ChargeResult
from apps.orders.services import cart_service, order_service, payment_service

CHECKOUT_DATA = {
    "full_name": "สมชาย ใจดี",
    "phone": "081-234-5678",
    "email": "buyer@example.com",
    "address_line": "99/1 ถนนสุขุมวิท",
    "province": "กรุงเทพมหานคร",
    "district": "วัฒนา",
    "subdistrict": "คลองเตยเหนือ",
    "postcode": "10110",
    "payment_method": "promptpay",
}


@override_settings(PAYMENT_GATEWAY="mock", CELERY_TASK_ALWAYS_EAGER=True, SHIPPING_FEE=50, FREE_SHIPPING_MIN=1000)
class CheckoutFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cat = Category.objects.create(name="เสริมสุขภาพ", slug="health")
        cls.p1 = Product.objects.create(category=cat, name="BELAX", slug="belax", price=Decimal("590"), pv=Decimal("50"))
        cls.p2 = Product.objects.create(
            category=cat, name="KERRA", slug="kerra", price=Decimal("395"), stock=1, track_stock=True
        )

    def add(self, product, qty=1):
        return self.client.post(reverse("orders:cart_add"), {"product_id": product.pk, "quantity": qty})

    def test_add_to_cart_updates_session_count(self):
        self.add(self.p1, 2)
        resp = self.client.post(
            reverse("orders:cart_add"), {"product_id": self.p1.pk, "quantity": 1}, headers={"HX-Request": "true"}
        )
        self.assertContains(resp, 'id="cart-count"')
        self.assertEqual(self.client.session[cart_service.CART_COUNT_KEY], 3)

    def test_stock_limit(self):
        resp = self.client.post(
            reverse("orders:cart_add"), {"product_id": self.p2.pk, "quantity": 2}, headers={"HX-Request": "true"}
        )
        self.assertContains(resp, "คงเหลือ 1")

    def test_shipping_fee_rules(self):
        self.assertEqual(cart_service.shipping_fee_for(Decimal("590")), Decimal("50"))
        self.assertEqual(cart_service.shipping_fee_for(Decimal("1000")), Decimal("0"))

    def test_full_checkout_and_mock_payment(self):
        self.add(self.p1, 2)
        with self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post(reverse("orders:checkout"), CHECKOUT_DATA)
        order = Order.objects.get()
        self.assertRedirects(resp, order.get_absolute_url())
        self.assertEqual(order.number, f"HB{order.pk:07d}")
        self.assertEqual(order.phone, "0812345678")
        self.assertEqual(order.subtotal, Decimal("1180"))
        self.assertEqual(order.shipping_fee, Decimal("0"))  # เกิน 1,000 ส่งฟรี
        self.assertEqual(order.total_pv, Decimal("100"))
        self.assertEqual(order.items.get().unit_price, Decimal("590"))
        self.assertEqual(self.client.session[cart_service.CART_COUNT_KEY], 0)

        payment = Payment.objects.get(order=order)
        self.assertEqual(payment.status, Payment.Status.AWAITING)  # mock สร้าง QR แล้ว
        self.assertTrue(payment.qr_image)

        # หน้าคำสั่งซื้อเปิดได้เฉพาะคนที่สั่ง
        self.assertContains(self.client.get(order.get_absolute_url()), order.number)
        self.assertEqual(self.client_class().get(order.get_absolute_url()).status_code, 404)

        with self.settings(DEBUG=True), self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("orders:simulate_payment", args=[order.public_id]))
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PAID)
        self.assertIsNotNone(order.paid_at)
        subjects = [m.subject for m in mail.outbox]
        self.assertTrue(any("ได้รับคำสั่งซื้อ" in s for s in subjects))
        self.assertTrue(any("ชำระเงิน" in s for s in subjects))

    def test_simulate_disabled_without_debug(self):
        self.add(self.p1)
        self.client.post(reverse("orders:checkout"), CHECKOUT_DATA)
        order = Order.objects.get()
        resp = self.client.post(reverse("orders:simulate_payment", args=[order.public_id]))
        self.assertEqual(resp.status_code, 404)

    def test_out_of_stock_rolls_back(self):
        self.add(self.p2, 1)
        Product.objects.filter(pk=self.p2.pk).update(stock=0)  # มีคนซื้อตัดหน้า
        resp = self.client.post(reverse("orders:checkout"), CHECKOUT_DATA)
        self.assertRedirects(resp, reverse("orders:cart"))
        self.assertFalse(Order.objects.exists())

    def test_cancel_restores_stock(self):
        self.add(self.p2, 1)
        self.client.post(reverse("orders:checkout"), CHECKOUT_DATA)
        order = Order.objects.get()
        self.p2.refresh_from_db()
        self.assertEqual(self.p2.stock, 0)
        self.assertTrue(order_service.cancel_order(order.pk))
        self.p2.refresh_from_db()
        self.assertEqual(self.p2.stock, 1)

    def test_invalid_phone_and_postcode(self):
        self.add(self.p1)
        resp = self.client.post(reverse("orders:checkout"), {**CHECKOUT_DATA, "phone": "123", "postcode": "abc"})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "เบอร์โทรศัพท์ 9-10 หลัก")
        self.assertFalse(Order.objects.exists())


class AddressTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        p = Province.objects.create(name_th="นนทบุรี")
        d = District.objects.create(province=p, name_th="ปากเกร็ด")
        cls.sub = SubDistrict.objects.create(district=d, name_th="คลองเกลือ", postcode="11120")
        cls.p, cls.d = p, d

    def test_options(self):
        resp = self.client.get(reverse("orders:address_options", args=["districts"]), {"province_id": self.p.pk})
        self.assertContains(resp, "ปากเกร็ด")
        resp = self.client.get(reverse("orders:address_options", args=["subdistricts"]), {"district_id": self.d.pk})
        self.assertContains(resp, 'data-postcode="11120"')

    @override_settings(PAYMENT_GATEWAY="mock", CELERY_TASK_ALWAYS_EAGER=True)
    def test_checkout_uses_database_names(self):
        cat = Category.objects.create(name="c", slug="c")
        prod = Product.objects.create(category=cat, name="x", slug="x", price=Decimal("10"))
        self.client.post(reverse("orders:cart_add"), {"product_id": prod.pk})
        data = {**CHECKOUT_DATA, "subdistrict_id": self.sub.pk, "province": "", "district": "", "subdistrict": "", "postcode": ""}
        self.client.post(reverse("orders:checkout"), data)
        order = Order.objects.get()
        self.assertEqual((order.province, order.district, order.subdistrict, order.postcode),
                         ("นนทบุรี", "ปากเกร็ด", "คลองเกลือ", "11120"))


@override_settings(PAYMENT_GATEWAY="omise", OMISE_SECRET_KEY="skey_test_x", CELERY_TASK_ALWAYS_EAGER=True)
class OmiseTests(TestCase):
    def setUp(self):
        cat = Category.objects.create(name="c", slug="c")
        Product.objects.create(category=cat, name="x", slug="x", price=Decimal("100"))
        self.order = Order.objects.create(
            number="HB1", payment_method="promptpay", total=Decimal("100"),
            **{k: v for k, v in CHECKOUT_DATA.items() if k != "payment_method"},
        )
        self.payment = Payment.objects.create(
            order=self.order, gateway="omise", method="promptpay", amount=Decimal("100"),
            status=Payment.Status.AWAITING, charge_id="chrg_test_1",
        )

    def test_webhook_verifies_with_api_before_marking_paid(self):
        result = ChargeResult(charge_id="chrg_test_1", status="successful")
        with mock.patch("apps.orders.payments.omise.OmiseGateway.retrieve_charge", return_value=result) as m, \
                self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post(
                reverse("orders:omise_webhook"),
                data=json.dumps({"key": "charge.complete", "data": {"object": "charge", "id": "chrg_test_1", "status": "successful"}}),
                content_type="application/json",
            )
        self.assertEqual(resp.status_code, 204)
        m.assert_called_once_with("chrg_test_1")
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.PAID)

    def test_webhook_ignores_unknown_ids(self):
        with mock.patch("apps.orders.payments.omise.OmiseGateway.retrieve_charge") as m:
            self.client.post(reverse("orders:omise_webhook"), data='{"data":{"object":"charge","id":"evil"}}',
                             content_type="application/json")
        m.assert_not_called()

    def test_mark_paid_is_idempotent(self):
        self.assertTrue(order_service.mark_paid(self.order.pk))
        self.assertFalse(order_service.mark_paid(self.order.pk))

    def test_failed_result(self):
        payment_service.apply_result(self.payment, ChargeResult(charge_id="chrg_test_1", status="failed", failure_message="insufficient_fund"))
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.PENDING_PAYMENT)
        self.assertEqual(self.payment.failure_message, "insufficient_fund")


class AddressStickyTests(AddressTests):
    def test_invalid_form_keeps_address_selection(self):
        cat = Category.objects.create(name="c2", slug="c2")
        prod = Product.objects.create(category=cat, name="y", slug="y", price=Decimal("10"))
        self.client.post(reverse("orders:cart_add"), {"product_id": prod.pk})
        resp = self.client.post(reverse("orders:checkout"), {**CHECKOUT_DATA, "phone": "1", "subdistrict_id": self.sub.pk})
        self.assertContains(resp, f'<option value="{self.sub.pk}" data-postcode="11120" selected>')
