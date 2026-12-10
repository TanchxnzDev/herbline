"""สร้างคำสั่งซื้อจากตะกร้า และเปลี่ยนสถานะคำสั่งซื้อ"""
from __future__ import annotations

from dataclasses import dataclass

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.catalog.services import stock_service
from apps.notifications import events as line_events
from apps.notifications.services import notify_service
from apps.orders.models import Cart, Order, OrderItem
from apps.orders.services import cart_service


class CheckoutError(Exception):
    pass


@dataclass
class ShippingInfo:
    full_name: str
    phone: str
    email: str
    address_line: str
    subdistrict: str
    district: str
    province: str
    postcode: str
    note: str = ""


def _order_number(order_id: int) -> str:
    return f"HB{order_id:07d}"


@transaction.atomic
def create_order_from_cart(
    cart: Cart, *, shipping: ShippingInfo, payment_method: str, user=None, referrer_code: str = "",
    member_pricing: bool = False,
) -> Order:
    """
    สร้างคำสั่งซื้อ + ตัดสต็อก ใน transaction เดียว
    (ถ้าสต็อกไม่พอ ทุกอย่างจะถูก rollback ไม่มีคำสั่งซื้อครึ่ง ๆ กลาง ๆ)
    """
    summary = cart_service.summarize(cart, member_pricing=member_pricing, payment_method=payment_method)
    if summary.is_empty:
        raise CheckoutError("ไม่มีสินค้าในตะกร้า")
    if payment_method not in Order.PaymentMethod.values:
        raise CheckoutError("วิธีชำระเงินไม่ถูกต้อง")
    is_cod = payment_method == Order.PaymentMethod.COD
    if is_cod and not settings.COD_ENABLED:
        raise CheckoutError("ยังไม่เปิดเก็บเงินปลายทาง")

    order = Order.objects.create(
        user=user if user and user.is_authenticated else None,
        payment_method=payment_method,
        # เก็บเงินปลายทาง: ไม่ต้องรอจ่าย ส่งเข้าคิวเตรียมสินค้าเลย (ชำระเมื่อพนักงานปิดงานว่าได้เงินแล้ว)
        status=Order.Status.PREPARING if is_cod else Order.Status.PENDING_PAYMENT,
        subtotal=summary.subtotal,
        shipping_fee=summary.shipping_fee,
        total=summary.total,
        total_pv=summary.total_pv,
        referrer_code=referrer_code[:30],
        **shipping.__dict__,
    )
    order.number = _order_number(order.pk)
    order.save(update_fields=["number"])

    OrderItem.objects.bulk_create(
        OrderItem(
            order=order,
            product=line.product,
            product_name=line.product.name,
            sku=line.product.sku,
            unit_price=line.unit_price,
            unit_pv=line.product.pv,
            quantity=line.quantity,
            line_total=line.line_total,
        )
        for line in summary.lines
    )
    try:
        stock_service.sell(order)
    except stock_service.OutOfStockError as exc:
        raise CheckoutError("สินค้าบางรายการมีไม่พอ กรุณาตรวจสอบตะกร้าอีกครั้ง") from exc
    cart.items.all().delete()
    notify_service.notify(line_events.ORDER_CREATED, order.pk)  # ส่งเข้ากลุ่ม LINE หลัง commit
    return order


@transaction.atomic
def mark_paid(order_id: int) -> bool:
    """เปลี่ยนเป็นชำระแล้ว คืน True ถ้าเปลี่ยนจริง (เรียกซ้ำได้ ไม่ส่งอีเมลซ้ำ)"""
    updated = Order.objects.filter(pk=order_id, status=Order.Status.PENDING_PAYMENT).update(
        status=Order.Status.PAID, paid_at=timezone.now(), updated_at=timezone.now()
    )
    if updated:
        from apps.billing.services import document_service
        from apps.orders.tasks import send_order_paid_email_task

        # ออกใบเสร็จใน transaction เดียวกัน: จ่ายสำเร็จ = มีใบเสร็จเสมอ (อีเมลแนบใบเสร็จได้ทันที)
        document_service.issue_receipt(order_id)

        transaction.on_commit(lambda: send_order_paid_email_task.delay(order_id))
        notify_service.notify(line_events.ORDER_PAID, order_id)
    return bool(updated)


@transaction.atomic
def confirm_cod_payment(order_id: int, *, user=None) -> bool:
    """เก็บเงินปลายทางได้แล้ว: บันทึกเวลาชำระ (นับเป็นยอดขายวันนี้) และออกเอกสาร"""
    updated = Order.objects.filter(
        pk=order_id, payment_method=Order.PaymentMethod.COD, paid_at__isnull=True,
    ).update(paid_at=timezone.now(), updated_at=timezone.now())
    if updated:
        from apps.billing.services import document_service

        document_service.issue_receipt(order_id, user=user)
    return bool(updated)


@transaction.atomic
def cancel_order(order_id: int, *, user=None) -> bool:
    """ยกเลิกคำสั่งซื้อที่ยังไม่ชำระ และคืนสต็อก"""
    order = Order.objects.select_for_update().filter(pk=order_id, status=Order.Status.PENDING_PAYMENT).first()
    if order is None:
        return False
    stock_service.restore(order, user=user)
    order.status = Order.Status.CANCELLED
    order.save(update_fields=["status", "updated_at"])
    return True
