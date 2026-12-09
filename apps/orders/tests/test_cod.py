"""เก็บเงินปลายทาง, กติกาค่าส่ง และใบส่งสินค้าชั่วคราว"""
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.billing.models import TaxDocument
from apps.billing.services import document_service
from apps.catalog.models import Category, Product
from apps.orders.models import Order, Payment
from apps.orders.services import cart_service, order_admin_service, payment_service

User = get_user_model()
CHECKOUT = {
    "full_name": "สมชาย ใจดี", "phone": "081-234-5678", "email": "buyer@example.com", "address_line": "99/1",
    "province": "กรุงเทพมหานคร", "district": "วัฒนา", "subdistrict": "คลองเตยเหนือ", "postcode": "10110",
}


@override_settings(SHIPPING_FEE=50, FREE_SHIPPING_MIN=300, COD_ENABLED=True, COD_SHIPPING_FEE=70)
class ShippingRuleTests(TestCase):
    def test_free_over_minimum_but_cod_always_pays(self):
        fee = cart_service.shipping_fee_for
        self.assertEqual(fee(Decimal("299"), "promptpay"), Decimal("50"))
        self.assertEqual(fee(Decimal("300"), "promptpay"), Decimal("0"))
        self.assertEqual(fee(Decimal("5000"), "cod"), Decimal("70"))
        self.assertEqual(fee(Decimal("0"), "cod"), Decimal("0"))


@override_settings(PAYMENT_GATEWAY="mock", CELERY_TASK_ALWAYS_EAGER=True, SHIPPING_FEE=50, FREE_SHIPPING_MIN=300,
                   COD_ENABLED=True, COD_SHIPPING_FEE=70, UNPAID_ORDER_HOURS=1)
class CodFlowTests(TestCase):
    def setUp(self):
        cat = Category.objects.create(name="c", slug="c")
        self.p = Product.objects.create(category=cat, name="BELAX", slug="belax", price=Decimal("590"),
                                        stock=5, track_stock=True)
        self.staff = User.objects.create_user("staff", password="x", is_staff=True)
        self.staff.groups.add(Group.objects.get(name="ผู้ดูแลระบบ"))

    def checkout(self, method):
        self.client.post(reverse("orders:cart_add"), {"product_id": self.p.pk, "quantity": 1})
        return self.client.post(reverse("orders:checkout"), {**CHECKOUT, "payment_method": method})

    def test_checkout_shows_both_fees_and_cod_charges_flat_fee(self):
        self.client.post(reverse("orders:cart_add"), {"product_id": self.p.pk, "quantity": 1})
        page = self.client.get(reverse("orders:checkout"))
        self.assertContains(page, "เก็บเงินปลายทาง")
        self.assertContains(page, "660.00")  # ยอดรวมแบบเก็บเงินปลายทาง (590 + 70)
        self.client.post(reverse("orders:checkout"), {**CHECKOUT, "payment_method": "cod"})
        order = Order.objects.get()
        self.assertEqual((order.status, order.shipping_fee, order.total), ("preparing", Decimal("70"), Decimal("660")))
        self.assertIsNone(order.paid_at)
        self.assertFalse(Payment.objects.exists())  # ไม่สร้าง QR
        self.p.refresh_from_db()
        self.assertEqual(self.p.stock, 4)
        self.assertContains(self.client.get(order.get_absolute_url()), "เก็บเงินปลายทาง")

    def test_not_auto_cancelled_and_not_counted_as_paid(self):
        self.checkout("cod")
        Order.objects.update(created_at="2020-01-01T00:00:00Z")
        self.assertEqual(payment_service.cancel_unpaid_orders(), 0)
        order = Order.objects.get()
        self.assertNotIn("paid", [s for s, _ in order_admin_service.allowed_next(order)])
        with self.assertRaises(document_service.DocumentError):
            document_service.issue_receipt(order.pk)

    def test_completed_records_payment_and_issues_document(self):
        self.checkout("cod")
        order = Order.objects.get()
        order_admin_service.set_tracking(order.pk, carrier="Kerry Express", tracking_number="K1", user=self.staff,
                                         notify=False)
        order_admin_service.change_status(order.pk, "completed", user=self.staff)
        order.refresh_from_db()
        self.assertIsNotNone(order.paid_at)
        self.assertEqual(TaxDocument.objects.filter(order=order).count(), 1)

    def test_refused_parcel_can_be_cancelled_and_restocked(self):
        self.checkout("cod")
        order = Order.objects.get()
        order_admin_service.set_tracking(order.pk, carrier="Kerry Express", tracking_number="K1", user=self.staff,
                                         notify=False)
        order_admin_service.change_status(order.pk, "cancelled", user=self.staff, note="ลูกค้าไม่รับ")
        self.p.refresh_from_db()
        self.assertEqual((Order.objects.get().status, self.p.stock), ("cancelled", 5))

    @override_settings(COD_ENABLED=False)
    def test_disabled(self):
        self.checkout("cod")
        self.assertFalse(Order.objects.exists())


@override_settings(PAYMENT_GATEWAY="mock", CELERY_TASK_ALWAYS_EAGER=True)
class DeliveryNoteTests(TestCase):
    def setUp(self):
        document_service.update_company(
            legal_name="บริษัท ก จำกัด", tax_id="0105542041361", address="กรุงเทพ", vat_registered=True,
            auto_document="delivery_note",
        )
        cat = Category.objects.create(name="c", slug="c")
        self.p = Product.objects.create(category=cat, name="x", slug="x", price=Decimal("1070"))
        self.client.post(reverse("orders:cart_add"), {"product_id": self.p.pk, "quantity": 1})
        self.client.post(reverse("orders:checkout"), {**CHECKOUT, "payment_method": "promptpay"})
        self.order = Order.objects.get()

    def paid(self):
        from apps.orders.services import order_service

        order_service.mark_paid(self.order.pk)
        return TaxDocument.objects.get(order=self.order)

    def test_paid_order_gets_delivery_note_without_vat(self):
        doc = self.paid()
        self.assertEqual((doc.doc_type, doc.title, doc.vat_registered, doc.vat_amount), (
            "delivery_note", "ใบส่งสินค้าชั่วคราว", False, Decimal("0")))
        self.assertTrue(doc.number.startswith("DN"))

    def test_tax_invoice_on_request_replaces_it(self):
        note = self.paid()
        tx = document_service.issue_tax_invoice(self.order.pk, name="บริษัท ลูกค้า", tax_id="0105542041361",
                                                branch="", address="กรุงเทพ", user=None)
        note.refresh_from_db()
        self.assertTrue(note.is_cancelled)
        self.assertEqual((tx.reference_id, tx.vat_amount), (note.pk, Decimal("70.00")))

    def test_cancel_paid_order_cancels_note_without_credit_note(self):
        note = self.paid()
        self.assertIsNone(document_service.issue_credit_note(self.order.pk, reason="ยกเลิก"))
        note.refresh_from_db()
        self.assertTrue(note.is_cancelled)
