"""จัดการกลุ่ม LINE: บอทถูกเชิญ/ถูกเตะ (จาก webhook) และอนุมัติ/ตั้งค่าในหลังบ้าน"""
from django.db import transaction
from django.utils import timezone

from apps.core.services import audit_service
from apps.notifications import events
from apps.notifications.models import LineGroup


def on_join(group_id: str, reply_token: str = "") -> LineGroup:
    """บอทถูกเชิญเข้ากลุ่ม: กลุ่มใหม่/เคยออกไป/เคยไม่อนุมัติ = รออนุมัติ (แอดมินต้องกดอนุมัติเสมอ), เคยอนุมัติแล้ว = ใช้ต่อ"""
    group, created = LineGroup.objects.get_or_create(group_id=group_id)
    if not created and group.status in (LineGroup.Status.LEFT, LineGroup.Status.REJECTED):
        group.status = LineGroup.Status.PENDING
        group.save(update_fields=["status", "updated_at"])
    from apps.notifications.tasks import join_followup_task

    transaction.on_commit(lambda: join_followup_task.delay(group.pk, reply_token))
    return group


def register_if_unknown(group_id: str) -> LineGroup | None:
    """เห็นข้อความในกลุ่มที่ยังไม่รู้จัก -> บันทึกเป็นรออนุมัติ (ไม่ตอบในกลุ่ม กันบอทพูดแทรกบทสนทนา)"""
    if LineGroup.objects.filter(group_id=group_id).exists():
        return None
    return on_join(group_id, reply_token="")


def on_leave(group_id: str) -> None:
    LineGroup.objects.filter(group_id=group_id).exclude(status=LineGroup.Status.REJECTED).update(
        status=LineGroup.Status.LEFT, updated_at=timezone.now(),
    )


def _clean_events(selected) -> list[str]:
    return [e for e in events.SUBSCRIBABLE if e in set(selected or [])]


@transaction.atomic
def approve(group: LineGroup, *, by, selected_events=None, show_full: bool = False) -> LineGroup:
    group.status = LineGroup.Status.APPROVED
    group.events = _clean_events(selected_events) if selected_events is not None else list(events.DEFAULT_EVENTS)
    group.show_full_customer = show_full
    group.approved_by = by
    group.approved_at = timezone.now()
    group.save()
    audit_service.log(by, "line.group.approve", group, {"events": group.events, "show_full": show_full})
    return group


@transaction.atomic
def update_settings(group: LineGroup, *, by, selected_events, show_full: bool) -> LineGroup:
    before = {"events": group.events, "show_full": group.show_full_customer}
    group.events = _clean_events(selected_events)
    group.show_full_customer = show_full
    group.save(update_fields=["events", "show_full_customer", "updated_at"])
    audit_service.log(by, "line.group.settings", group, {"before": before, "after": {"events": group.events, "show_full": show_full}})
    return group


@transaction.atomic
def reject(group: LineGroup, *, by) -> LineGroup:
    """ไม่อนุมัติ / เลิกส่ง: หยุดส่งทันที และให้บอทออกจากกลุ่ม"""
    was_in_group = group.status != LineGroup.Status.LEFT
    group.status = LineGroup.Status.REJECTED
    group.save(update_fields=["status", "updated_at"])
    audit_service.log(by, "line.group.reject", group)
    if was_in_group:
        from apps.notifications.tasks import leave_group_task

        transaction.on_commit(lambda: leave_group_task.delay(group.group_id))
    return group
