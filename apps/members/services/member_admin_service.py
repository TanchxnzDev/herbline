"""งานของพนักงานกับสมาชิก"""
from django.db import transaction

from apps.core.services import audit_service
from apps.members.models import Member


@transaction.atomic
def set_status(member_id: int, status: str, *, user) -> Member:
    member = Member.objects.select_for_update().select_related("user").get(pk=member_id)
    if status not in Member.Status.values:
        raise ValueError("สถานะไม่ถูกต้อง")
    old = member.status
    member.status = status
    member.save(update_fields=["status", "updated_at"])
    # ระงับ = เข้าสู่ระบบไม่ได้ด้วย
    member.user.is_active = status == Member.Status.ACTIVE
    member.user.save(update_fields=["is_active"])
    audit_service.log(user, "member.status", member, {"status": [old, status]})
    return member
