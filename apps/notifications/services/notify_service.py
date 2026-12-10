"""
ส่งแจ้งเตือนเข้ากลุ่ม LINE

จุดอื่นในระบบเรียกแค่ notify(event, id) ทุกอย่างที่เหลือ (ดึงข้อมูล, เรียก LINE) ทำใน Celery หลัง commit
ถ้า LINE ล่ม/โควตาหมด การสั่งซื้อและอีเมลไม่กระทบ แค่บันทึกว่าส่งไม่สำเร็จให้เห็นในหลังบ้าน
"""
import logging

from django.db import transaction
from django.utils import timezone

from apps.notifications import events
from apps.notifications.models import LineGroup, LineNotification
from apps.notifications.selectors import notify_selector as sel
from apps.notifications.services import line_api
from apps.notifications.services import message_builder as mb

logger = logging.getLogger(__name__)

# เหตุการณ์ -> (ดึงข้อมูล, สร้างการ์ด, ข้อความอ้างอิงในประวัติ)
_EVENTS = {
    events.ORDER_CREATED: (sel.get_order, mb.order_created, lambda o: o.number),
    events.ORDER_PAID: (sel.get_order, mb.order_paid, lambda o: o.number),
    events.PAID_AFTER_CANCEL: (sel.get_payment, mb.paid_after_cancel, lambda p: p.order.number),
    events.LOW_STOCK: (sel.get_product, mb.low_stock, lambda p: (p.sku or p.name)[:60]),
    events.PRIVACY_REQUEST: (sel.get_data_request, mb.privacy_request, lambda r: r.member_code or f"#{r.pk}"),
    events.DAILY_SUMMARY: (lambda _id: sel.daily_summary(), mb.daily_summary, lambda d: f"{d['day']:%Y-%m-%d}"),
}


def notify(event: str, ref_id: int | None = None) -> None:
    """เรียกจาก service อื่น: ส่งหลัง transaction commit (ถ้า rollback ก็ไม่ส่ง)"""
    if not line_api.can_send():
        return
    from apps.notifications.tasks import dispatch_event_task

    transaction.on_commit(lambda: dispatch_event_task.delay(event, ref_id))


def dispatch_event(event: str, ref_id: int | None = None) -> list[int]:
    """สร้างรายการรอส่งของทุกกลุ่มที่รับเหตุการณ์นี้ คืน id ของ LineNotification ที่สร้าง"""
    if event not in _EVENTS:
        raise ValueError(f"ไม่รู้จักเหตุการณ์ {event}")
    groups = sel.approved_groups_for(event)
    if not groups:
        return []
    load, build, ref = _EVENTS[event]
    obj = load(ref_id)
    if obj is None:
        return []
    messages = {}  # สร้างการ์ดแค่ 2 แบบ (ย่อ/เต็ม) ไม่ว่าจะมีกี่กลุ่ม
    rows = []
    for group in groups:
        full = group.show_full_customer
        if full not in messages:
            messages[full] = build(obj, show_full=full)
        rows.append(LineNotification(group=group, event=event, reference=ref(obj), message=messages[full]))
    return [n.pk for n in LineNotification.objects.bulk_create(rows)]


def queue_test(group: LineGroup) -> LineNotification:
    return LineNotification.objects.create(group=group, event=events.TEST, reference=group.name[:60],
                                           message=mb.test_message(group.name))


def deliver(notification_id: int, *, final_attempt: bool = True) -> str:
    """
    ส่ง 1 รายการ คืน "sent" / "failed" / "retry" (ให้ task ลองใหม่)
    ใช้ retry_key เดิมทุกครั้ง: ถ้าครั้งก่อน LINE รับไปแล้ว ครั้งนี้จะไม่ซ้ำในกลุ่ม
    """
    n = LineNotification.objects.select_related("group").filter(pk=notification_id).first()
    if n is None or n.status == LineNotification.Status.SENT:
        return "sent"
    if n.group is None or n.group.status != LineGroup.Status.APPROVED:
        return _fail(n, "กลุ่มนี้ไม่ได้อนุมัติแล้ว จึงไม่ส่ง")
    if not line_api.can_send():
        return _fail(n, "ปิดการส่ง LINE อยู่ (LINE_BOT_ENABLED หรือยังไม่ได้ใส่ token)")
    n.attempts += 1
    try:
        line_api.push(n.group.group_id, [n.message], retry_key=str(n.retry_key))
    except line_api.LineApiError as exc:
        if exc.retryable and not final_attempt:
            n.error = str(exc)
            n.save(update_fields=["attempts", "error"])
            return "retry"
        reason = "โควตาข้อความ LINE เดือนนี้หมดแล้ว" if exc.quota_exceeded else str(exc)
        logger.warning("LINE push failed %s: %s", n.pk, exc)
        return _fail(n, reason)
    n.status = LineNotification.Status.SENT
    n.sent_at = timezone.now()
    n.error = ""
    n.save(update_fields=["status", "sent_at", "error", "attempts"])
    return "sent"


def _fail(n: LineNotification, reason: str) -> str:
    n.status = LineNotification.Status.FAILED
    n.error = reason[:500]
    n.save(update_fields=["status", "error", "attempts"])
    return "failed"


def requeue(notification_id: int) -> bool:
    """ปุ่ม "ส่งอีกครั้ง" ในหลังบ้าน (เฉพาะรายการที่ส่งไม่สำเร็จ)"""
    updated = LineNotification.objects.filter(pk=notification_id, status=LineNotification.Status.FAILED).update(
        status=LineNotification.Status.QUEUED, error="",
    )
    if updated:
        from apps.notifications.tasks import push_notification_task

        transaction.on_commit(lambda: push_notification_task.delay(notification_id))
    return bool(updated)
