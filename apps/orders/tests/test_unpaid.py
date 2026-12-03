"""ยกเลิกคำสั่งซื้อที่ไม่จ่าย, ตรวจยอดซ้ำ, เงินเข้าหลังยกเลิก"""
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.conf import settings
from django.test import TestCase, override_settings
from django.utils import timezone
from django.utils.module_loading import import_string

from apps.catalog.models import Category, Product
from apps.orders.models import Order, OrderItem, Payment
from apps.orders.payments.base import ChargeResult, PaymentGatewayError
from apps.orders.services import payment_service

GATEWAY = "apps.orders.services.payment_service.get_gateway"


@override_settings(CELERY_TASK_ALWAYS_EAGER=True, UNPAID_ORDER_HOURS=48)
class UnpaidOrderTests(TestCase):
    def setUp(self):
        cat = Category.objects.create(name="c", slug="c")
        self.p = Product.objects.create(category=cat, name="x", slug="x", price=Decimal("100"), stock=3, track_stock=True)

    def order(self, hours, number="HB1", **payment):
        o = Order.objects.create(
            number=number, total=Decimal("100"), payment_method="promptpay", full_name="ก", phone="0800000000",
            email="c@example.com", address_line="1", subdistrict="a", district="b", province="นนทบุรี", postcode="11120",
        )
        Order.objects.filter(pk=o.pk).update(created_at=timezone.now() - timedelta(hours=hours))
        OrderItem.objects.create(order=o, product=self.p, product_name="x", unit_price=100, quantity=2, line_total=200)
        if payment:
            Payment.objects.create(order=o, gateway="omise", method="promptpay", amount=100, **payment)
        return o

    def status(self, o):
        o.refresh_from_db()
        return o.status

    def gateway(self, status):
        return mock.Mock(retrieve_charge=mock.Mock(return_value=ChargeResult(charge_id="chrg_1", status=status)))

    def test_old_unpaid_is_cancelled_and_stock_restored(self):
        old, new = self.order(49), self.order(1, "HB2")
        self.assertEqual(payment_service.cancel_unpaid_orders(), 1)
        self.assertEqual((self.status(old), self.status(new)), ("cancelled", "pending_payment"))
        self.p.refresh_from_db()
        self.assertEqual(self.p.stock, 5)
        self.assertEqual(payment_service.cancel_unpaid_orders(), 0)

    def test_paid_at_gateway_is_not_cancelled(self):
        o = self.order(49, status="awaiting", charge_id="chrg_1")
        with mock.patch(GATEWAY, return_value=self.gateway("successful")):
            self.assertEqual(payment_service.cancel_unpaid_orders(), 0)
        self.assertEqual(self.status(o), "paid")

    def test_gateway_down_or_live_qr_skips(self):
        down = self.order(49, status="awaiting", charge_id="chrg_1")
        live = self.order(49, "HB2", status="awaiting", charge_id="chrg_2", expires_at=timezone.now() + timedelta(hours=1))
        with mock.patch(GATEWAY, side_effect=PaymentGatewayError("down")):
            self.assertEqual(payment_service.cancel_unpaid_orders(), 0)
        self.assertEqual((self.status(down), self.status(live)), ("pending_payment", "pending_payment"))

    @override_settings(UNPAID_ORDER_HOURS=0)
    def test_zero_disables(self):
        self.order(1000)
        self.assertEqual(payment_service.cancel_unpaid_orders(), 0)

    def test_recheck_marks_paid_when_webhook_lost(self):
        o = self.order(1, status="awaiting", charge_id="chrg_1")
        with mock.patch(GATEWAY, return_value=self.gateway("successful")):
            self.assertEqual(payment_service.recheck_payments(), 1)
        self.assertEqual(self.status(o), "paid")

    def test_money_after_cancel_alerts(self):
        o = self.order(1, status="awaiting", charge_id="chrg_1")
        Order.objects.filter(pk=o.pk).update(status="cancelled")
        with mock.patch(GATEWAY, return_value=self.gateway("successful")), self.assertLogs("herbline.alerts", "ERROR") as logs:
            payment_service.recheck_payments()
        self.assertIn("HB1", logs.output[0])
        self.assertEqual(self.status(o), "cancelled")

    def test_beat_schedule_tasks_exist(self):
        for entry in settings.CELERY_BEAT_SCHEDULE.values():
            self.assertEqual(import_string(entry["task"]).name, entry["task"])
