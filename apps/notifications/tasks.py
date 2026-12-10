"""งานที่เรียก LINE API ทั้งหมด (ไม่ทำใน request ของผู้ใช้)"""
import logging

from celery import shared_task
from django.core.cache import cache
from django.utils import timezone

from apps.notifications import events
from apps.notifications.models import LineGroup
from apps.notifications.services import line_api, notify_service
from apps.notifications.services import message_builder as mb

logger = logging.getLogger(__name__)
QUOTA_CACHE_KEY = "line:quota"
MAX_RETRIES = 5


@shared_task
def dispatch_event_task(event: str, ref_id: int | None = None) -> int:
    ids = notify_service.dispatch_event(event, ref_id)
    for pk in ids:
        push_notification_task.delay(pk)
    return len(ids)


@shared_task(bind=True, max_retries=MAX_RETRIES)
def push_notification_task(self, notification_id: int) -> str:
    result = notify_service.deliver(notification_id, final_attempt=self.request.retries >= MAX_RETRIES)
    if result == "retry":
        # 30 วิ, 1 นาที, 2 นาที, ... (LINE ล่ม/ส่งถี่เกิน)
        raise self.retry(countdown=30 * 2 ** self.request.retries)
    return result


@shared_task
def daily_summary_task() -> int:
    return dispatch_event_task(events.DAILY_SUMMARY)


@shared_task
def join_followup_task(group_pk: int, reply_token: str = "") -> None:
    """หลังบอทถูกเชิญ: ดึงชื่อกลุ่ม/จำนวนคน แล้วตอบในกลุ่ม (reply ไม่นับโควตา)"""
    group = LineGroup.objects.filter(pk=group_pk).first()
    if group is None or not line_api.is_configured():
        return
    refresh_group_info(group)
    if not reply_token:
        return
    if group.status == LineGroup.Status.APPROVED:
        msg = "บอทแจ้งเตือน Herbline กลับมาในกลุ่มนี้แล้ว จะส่งแจ้งเตือนตามที่ตั้งไว้"
    else:
        msg = "สวัสดีครับ บอทแจ้งเตือน Herbline พร้อมแล้ว รอแอดมินอนุมัติกลุ่มนี้ในหลังบ้าน (เมนู แจ้งเตือน LINE) แล้วจะเริ่มส่งแจ้งเตือน"
    try:
        line_api.reply(reply_token, [mb.text(msg)])
    except line_api.LineApiError as exc:
        logger.warning("LINE reply on join failed: %s", exc)


def refresh_group_info(group: LineGroup) -> None:
    fields = []
    try:
        name = line_api.group_summary(group.group_id).get("groupName", "")
        if name:
            group.name, fields = name[:200], ["name"]
        group.member_count = line_api.group_member_count(group.group_id)
        fields.append("member_count")
    except line_api.LineApiError as exc:
        logger.warning("LINE group info %s: %s", group.group_id, exc)
    if fields:
        group.save(update_fields=[*fields, "updated_at"])


@shared_task
def refresh_group_info_task(group_pk: int) -> None:
    group = LineGroup.objects.filter(pk=group_pk).first()
    if group and line_api.is_configured():
        refresh_group_info(group)


@shared_task
def leave_group_task(group_id: str) -> None:
    if not line_api.is_configured():
        return
    try:
        line_api.leave_group(group_id)
    except line_api.LineApiError as exc:
        logger.warning("LINE leave %s: %s", group_id, exc)


@shared_task
def refresh_quota_task() -> dict | None:
    if not line_api.is_configured():
        return None
    try:
        data = {**line_api.quota(), "checked_at": timezone.now()}
    except line_api.LineApiError as exc:
        logger.warning("LINE quota: %s", exc)
        return None
    cache.set(QUOTA_CACHE_KEY, data, 60 * 60 * 6)
    return data
