"""สร้างคำสั่งซื้อจากตะกร้า และเปลี่ยนสถานะคำสั่งซื้อ"""
from __future__ import annotations

from dataclasses import dataclass

from django.db import transaction
from django.utils import timezone

from apps.catalog.services.product_service import OutOfStockError, adjust_stock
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
    summary = cart_service.summarize(cart, member_pricing=member_pricing)
    if summary.is_empty:
        raise CheckoutError("ไม่มีสินค้าในตะกร้า")
    if payment_method not in Order.PaymentMethod.values:
        raise CheckoutError("วิธีชำระเงินไม่ถูกต้อง")

    order = Order.objects.create(
        user=user if user and user.is_authenticated else None,
        payment_method=payment_method,
        subtotal=summary.subtotal,
        shipping_fee=summary.shipping_fee,
        total=summary.total,
        total_pv=summary.total_pv,
        referrer_code=referrer_code[:30],
        **shipping.__dict__,
    )
    order.number = _order_number(order.pk)
    order.save(update_fields=["number"])

    try:
        for line in summary.lines:
            adjust_stock(line.product.pk, -line.quantity)
    except OutOfStockError as exc:
        raise CheckoutError("สินค้าบางรายการมีไม่พอ กรุณาตรวจสอบตะกร้าอีกครั้ง") from exc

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
    cart.items.all().delete()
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
    return bool(updated)


@transaction.atomic
def cancel_order(order_id: int) -> bool:
    """ยกเลิกคำสั่งซื้อที่ยังไม่ชำระ และคืนสต็อก"""
    order = Order.objects.select_for_update().filter(pk=order_id, status=Order.Status.PENDING_PAYMENT).first()
    if order is None:
        return False
    for product_id, qty in order.items.exclude(product=None).values_list("product_id", "quantity"):
        adjust_stock(product_id, qty)
    order.status = Order.Status.CANCELLED
    order.save(update_fields=["status", "updated_at"])
    return True
