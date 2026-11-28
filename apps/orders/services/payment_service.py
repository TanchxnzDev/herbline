"""
ขั้นตอนการชำระเงิน

  view: start_payment()  -> สร้าง Payment(pending) แล้วส่งงานเข้า Celery
  task: create_charge()  -> เรียก gateway สร้าง charge / QR
  view: หน้าเว็บ poll สถานะผ่าน HTMX จนได้ QR หรือจ่ายสำเร็จ
  webhook / return: refresh_payment() ใน Celery -> ถ้าสำเร็จ mark_paid()
"""
from __future__ import annotations

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from apps.orders.models import Order, Payment
from apps.orders.payments.base import ChargeResult, PaymentGatewayError, get_gateway
from apps.orders.services import order_service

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
        order_service.mark_paid(payment.order_id)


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
