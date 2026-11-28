"""งานของพนักงานกับคำสั่งซื้อ: เปลี่ยนสถานะ ใส่เลขพัสดุ (ทุกการกระทำบันทึก AuditLog)"""
from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from apps.core.services import audit_service
from apps.orders.models import Order
from apps.orders.services import order_service

S = Order.Status

# สถานะที่เปลี่ยนไปได้จากแต่ละสถานะ
TRANSITIONS: dict[str, set[str]] = {
    S.PENDING_PAYMENT: {S.PAID, S.CANCELLED},
    S.PAID: {S.PREPARING, S.SHIPPED, S.CANCELLED},
    S.PREPARING: {S.SHIPPED, S.CANCELLED},
    S.SHIPPED: {S.COMPLETED},
    S.COMPLETED: set(),
    S.CANCELLED: set(),
}


class OrderActionError(Exception):
    pass


def allowed_next(order: Order) -> list[tuple[str, str]]:
    return [(s, S(s).label) for s in S.values if s in TRANSITIONS.get(order.status, set())]


@transaction.atomic
def change_status(order_id: int, new_status: str, *, user, note: str = "") -> Order:
    order = Order.objects.select_for_update().get(pk=order_id)
    old = order.status
    if new_status not in TRANSITIONS.get(old, set()):
        raise OrderActionError(f"เปลี่ยนจาก '{S(old).label}' เป็น '{S(new_status).label}' ไม่ได้")
    if new_status == S.SHIPPED and not order.tracking_number:
        raise OrderActionError("กรุณาใส่เลขพัสดุก่อนเปลี่ยนเป็นจัดส่งแล้ว")

    if new_status == S.PAID:
        order_service.mark_paid(order.pk)  # รับชำระนอกระบบ เช่น โอนเงิน (ส่งอีเมลให้ลูกค้าด้วย)
    elif new_status == S.CANCELLED:
        if old == S.PENDING_PAYMENT:
            order_service.cancel_order(order.pk)  # คืนสต็อก
        else:
            _cancel_paid(order, user=user, note=note)
    else:
        Order.objects.filter(pk=order.pk).update(status=new_status, updated_at=timezone.now())

    order.refresh_from_db()
    audit_service.log(user, "order.status", order, {"status": [old, new_status], "note": note})
    return order


def _cancel_paid(order: Order, *, user=None, note: str = "") -> None:
    """ยกเลิกคำสั่งซื้อที่จ่ายแล้ว: คืนสต็อก + ออกใบลดหนี้ (การคืนเงินทำที่ Omise Dashboard)"""
    from apps.billing.services import document_service
    from apps.catalog.services.product_service import adjust_stock

    document_service.issue_credit_note(order.pk, reason=note or "ยกเลิกคำสั่งซื้อ", user=user)

    for product_id, qty in order.items.exclude(product=None).values_list("product_id", "quantity"):
        adjust_stock(product_id, qty)
    Order.objects.filter(pk=order.pk).update(status=S.CANCELLED, updated_at=timezone.now())


@transaction.atomic
def set_tracking(order_id: int, *, carrier: str, tracking_number: str, user, notify: bool = True) -> Order:
    order = Order.objects.select_for_update().get(pk=order_id)
    if order.status not in (S.PAID, S.PREPARING, S.SHIPPED):
        raise OrderActionError("ใส่เลขพัสดุได้เฉพาะคำสั่งซื้อที่ชำระเงินแล้ว")
    changes = audit_service.diff(order, {"carrier": carrier, "tracking_number": tracking_number})
    order.carrier = carrier.strip()[:50]
    order.tracking_number = tracking_number.strip()[:50]
    was = order.status
    order.status = S.SHIPPED
    order.save(update_fields=["carrier", "tracking_number", "status", "updated_at"])
    audit_service.log(user, "order.tracking", order, {**changes, "status": [was, S.SHIPPED]})
    if notify:
        from apps.orders.tasks import send_order_shipped_email_task

        transaction.on_commit(lambda: send_order_shipped_email_task.delay(order.pk))
    return order


@transaction.atomic
def bulk_change_status(order_ids: list[int], new_status: str, *, user) -> tuple[int, list[str]]:
    """เปลี่ยนสถานะหลายรายการ คืน (สำเร็จกี่รายการ, ข้อความผิดพลาด)"""
    done, errors = 0, []
    for oid in order_ids:
        try:
            change_status(oid, new_status, user=user)
            done += 1
        except (OrderActionError, Order.DoesNotExist) as exc:
            number = Order.objects.filter(pk=oid).values_list("number", flat=True).first() or oid
            errors.append(f"{number}: {exc}")
    return done, errors
