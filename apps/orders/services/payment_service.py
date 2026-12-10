"""
ขั้นตอนการชำระเงิน

  view: start_payment()  -> สร้าง Payment(pending) แล้วส่งงานเข้า Celery
  task: create_charge()  -> เรียก gateway สร้าง charge / QR
  view: หน้าเว็บ poll สถานะผ่าน HTMX จนได้ QR หรือจ่ายสำเร็จ
  webhook / return: refresh_payment() ใน Celery -> ถ้าสำเร็จ mark_paid()
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from apps.core.services import audit_service
from apps.orders.models import Order, Payment
from apps.orders.payments.base import ChargeResult, PaymentGatewayError, get_gateway
from apps.orders.services import order_service

logger = logging.getLogger(__name__)
# production ส่ง logger นี้เป็นอีเมลหา ADMINS
alerts = logging.getLogger("herbline.alerts")

ACTIVE = (Payment.Status.PENDING, Payment.Status.AWAITING)


def latest_payment(order: Order) -> Payment | None:
    return order.payments.order_by("-created_at").first()


@transaction.atomic
def start_payment(order: Order, *, card_token: str = "") -> Payment:
    """สร้างรายการชำระเงินใหม่ (หรือใช้อันเดิมที่ยังไม่หมดอายุ) แล้วส่งงานสร้าง charge เข้า Celery"""
    if not order.is_payable:
        raise PaymentGatewayError("คำสั่งซื้อนี้ชำระเงินไม่ได้แล้ว")
    current = latest_payment(order)
    if (
        current
        and current.status in ACTIVE
        and current.method == order.payment_method
        and not card_token
        and (current.expires_at is None or current.expires_at > timezone.now())
    ):
        return current

    payment = Payment.objects.create(
        order=order,
        gateway=settings.PAYMENT_GATEWAY,
        method=order.payment_method,
        amount=order.total,
    )
    from apps.orders.tasks import create_charge_task

    transaction.on_commit(lambda: create_charge_task.delay(payment.pk, card_token))
    return payment


def return_uri(order: Order) -> str:
    return f"{settings.SITE_URL.rstrip('/')}{order.get_absolute_url()}?returned=1"


def create_charge(payment_id: int, card_token: str = "") -> None:
    payment = Payment.objects.select_related("order").get(pk=payment_id)
    if payment.status not in ACTIVE or payment.charge_id:
        return
    gateway = get_gateway(payment.gateway)
    order = payment.order
    try:
        if payment.method == Order.PaymentMethod.PROMPTPAY:
            result = gateway.create_promptpay_charge(
                amount=payment.amount, reference=order.number, return_uri=return_uri(order)
            )
        else:
            result = gateway.create_card_charge(
                amount=payment.amount, reference=order.number, token=card_token, return_uri=return_uri(order)
            )
    except PaymentGatewayError as exc:
        payment.status = Payment.Status.FAILED
        payment.failure_message = str(exc)[:255]
        payment.save(update_fields=["status", "failure_message", "updated_at"])
        return
    apply_result(payment, result)


def apply_result(payment: Payment, result: ChargeResult) -> None:
    payment.charge_id = result.charge_id
    payment.status = result.status
    payment.authorize_uri = result.authorize_uri
    payment.expires_at = result.expires_at
    payment.failure_message = result.failure_message[:255]
    payment.raw = result.raw
    if result.qr_image_bytes and not payment.qr_image:
        payment.qr_image.save(f"{result.charge_id}{result.qr_image_ext}", ContentFile(result.qr_image_bytes), save=False)
    payment.save()
    if payment.status == Payment.Status.SUCCESSFUL:
        _order_paid(payment)


def _order_paid(payment: Payment) -> None:
    if order_service.mark_paid(payment.order_id):
        return
    order = Order.objects.only("number", "status").get(pk=payment.order_id)
    if order.status == Order.Status.CANCELLED:
        # เงินเข้าหลังยกเลิก (สต็อกคืนไปแล้ว): ต้องมีคนตัดสินใจคืนเงินหรือส่งของ
        alerts.error("ลูกค้าจ่ายเงินหลังคำสั่งซื้อถูกยกเลิก: %s ยอด %s บาท charge %s ต้องคืนเงินหรือสร้างคำสั่งซื้อใหม่",
                     order.number, payment.amount, payment.charge_id)
        from apps.notifications import events as line_events
        from apps.notifications.services import notify_service

        notify_service.notify(line_events.PAID_AFTER_CANCEL, payment.pk)


def recheck_payments(*, days: int = 3, limit: int = 50) -> int:
    """
    ถาม gateway ซ้ำสำหรับรายการที่ยังรอจ่าย กันกรณี webhook มาไม่ถึง
    เรียงจากที่ไม่ได้ตรวจนานสุด (apply_result อัปเดต updated_at) จึงวนครบทุกรายการ
    """
    payments = Payment.objects.filter(
        status__in=ACTIVE, gateway="omise", created_at__gte=timezone.now() - timedelta(days=days),
    ).exclude(charge_id="").order_by("updated_at").values_list("charge_id", flat=True)[:limit]
    checked = 0
    for charge_id in payments:
        try:
            refresh_payment(charge_id)
            checked += 1
        except PaymentGatewayError as exc:
            logger.warning("recheck payment %s: %s", charge_id, exc)
    return checked


def cancel_unpaid_orders(*, limit: int = 100) -> int:
    """
    ยกเลิกคำสั่งซื้อที่ไม่จ่ายเกิน UNPAID_ORDER_HOURS และคืนสต็อก (0 = ปิด)
    ก่อนยกเลิกถาม gateway อีกครั้ง ถ้าถามไม่ได้หรือ QR ยังไม่หมดอายุ จะข้ามไปรอบหน้า
    """
    hours = settings.UNPAID_ORDER_HOURS
    if not hours:
        return 0
    now = timezone.now()
    orders = Order.objects.filter(
        status=Order.Status.PENDING_PAYMENT, created_at__lt=now - timedelta(hours=hours),
    ).prefetch_related("payments").order_by("created_at")[:limit]
    cancelled = 0
    for order in orders:
        active = [p for p in order.payments.all() if p.status in ACTIVE and p.charge_id]
        if any(p.expires_at and p.expires_at > now for p in active):
            continue
        try:
            for payment in active:
                if payment.gateway != "mock":
                    refresh_payment(payment.charge_id)
        except PaymentGatewayError as exc:
            logger.warning("cancel unpaid %s: %s", order.number, exc)
            continue
        # cancel_order ล็อกแถวและตรวจสถานะซ้ำ ถ้าเพิ่งจ่ายจะไม่ถูกยกเลิก
        if order_service.cancel_order(order.pk):
            audit_service.log(None, "order.auto_cancel", order, {"reason": f"ไม่ชำระภายใน {hours} ชั่วโมง"})
            cancelled += 1
    return cancelled


def refresh_payment(charge_id: str) -> None:
    """ดึงสถานะล่าสุดจาก gateway (เรียกจาก webhook / ลูกค้ากลับจากหน้า 3-D Secure)"""
    payment = Payment.objects.filter(charge_id=charge_id).first()
    if payment is None or payment.status == Payment.Status.SUCCESSFUL:
        return
    result = get_gateway(payment.gateway).retrieve_charge(charge_id)
    apply_result(payment, result)


def simulate_success(payment: Payment) -> None:
    """เฉพาะ mock gateway ตอน DEBUG: ทำเหมือนลูกค้าสแกนจ่ายแล้ว"""
    if payment.gateway != "mock" or not settings.DEBUG:
        raise PermissionError("ใช้ได้เฉพาะโหมดทดสอบ")
    payment.status = Payment.Status.SUCCESSFUL
    payment.save(update_fields=["status", "updated_at"])
    order_service.mark_paid(payment.order_id)
