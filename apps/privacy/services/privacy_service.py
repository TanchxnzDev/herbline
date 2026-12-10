"""
PDPA: บันทึกการยินยอม, รับคำขอใช้สิทธิ, ส่งออกข้อมูลของบุคคล, ปิดบังข้อมูล (anonymize)

ทำไม "ปิดบัง" ไม่ "ลบทิ้ง":
- คำสั่งซื้อและใบเสร็จต้องเก็บ 5 ปีตามกฎหมายภาษี (PDPA ยกเว้นให้เก็บเพื่อปฏิบัติตามกฎหมาย)
  จึงลบเฉพาะข้อมูลที่ระบุตัวคนได้ (ชื่อ เบอร์ อีเมล ที่อยู่) ส่วนยอดเงิน/สินค้ายังอยู่ให้รายงานถูกต้อง
- สมาชิกอยู่ในสายงานของคนอื่น ถ้าลบแถวทิ้งสายงานจะขาด จึงเก็บรหัสสมาชิกกับตำแหน่งในสายงานไว้
- ใบเสร็จ/ใบกำกับภาษีที่ออกไปแล้วไม่แก้ (เป็นเอกสารทางภาษี)
"""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from apps.core.services import audit_service
from apps.core.services.login_throttle import client_ip
from apps.orders.models import Cart, Order
from apps.privacy.models import ConsentRecord, DataRequest

User = get_user_model()
REMOVED = "(ลบตามคำขอ)"


class PrivacyError(Exception):
    pass


# ---------------------------------------------------------------------------
# การยินยอม
# ---------------------------------------------------------------------------
def record_consent(user, method: str, request=None) -> ConsentRecord:
    ip = client_ip(request) if request is not None else None
    return ConsentRecord.objects.create(
        user=user, method=method, policy_version=settings.PRIVACY_POLICY_VERSION,
        ip_address=ip if ip and ip != "unknown" else None,
    )


# ---------------------------------------------------------------------------
# คำขอใช้สิทธิ
# ---------------------------------------------------------------------------
def submit_request(user, *, kind: str, details: str = "") -> DataRequest:
    if DataRequest.objects.filter(user=user, kind=kind, status=DataRequest.Status.NEW).exists():
        raise PrivacyError("มีคำขอประเภทนี้ที่รอดำเนินการอยู่แล้ว")
    member = getattr(user, "member", None)
    req = DataRequest.objects.create(
        user=user, kind=kind, details=details.strip()[:2000], member_code=member.code if member else "",
    )
    from apps.notifications import events as line_events
    from apps.notifications.services import notify_service

    notify_service.notify(line_events.PRIVACY_REQUEST, req.pk)
    return req


@transaction.atomic
def close_request(request_id: int, *, status: str, note: str, by) -> DataRequest:
    req = DataRequest.objects.select_for_update().get(pk=request_id)
    req.status = status
    req.staff_note = note
    req.handled_by = by
    req.handled_at = timezone.now()
    req.save(update_fields=["status", "staff_note", "handled_by", "handled_at", "updated_at"])
    audit_service.log(by, "privacy.request", req, {"status": status})
    return req


# ---------------------------------------------------------------------------
# ส่งออกข้อมูล (สิทธิขอสำเนา)
# ---------------------------------------------------------------------------
def export_user_data(user) -> dict:
    member = getattr(user, "member", None)
    orders = (Order.objects.filter(user=user).prefetch_related("items")
              .only("number", "created_at", "status", "total", "full_name", "phone", "email",
                    "address_line", "subdistrict", "district", "province", "postcode"))
    return {
        "exported_at": timezone.now().isoformat(),
        "account": {
            "username": user.username, "first_name": user.first_name, "last_name": user.last_name,
            "email": user.email, "date_joined": user.date_joined.isoformat(),
        },
        "member": None if member is None else {
            "code": member.code, "phone": member.phone,
            "sponsor_code": member.sponsor.code if member.sponsor_id else "",
            "line_display_name": member.line_display_name, "joined": member.created_at.isoformat(),
        },
        "orders": [
            {
                "number": o.number, "created_at": o.created_at.isoformat(), "status": o.get_status_display(),
                "total": str(o.total), "ship_to": {"name": o.full_name, "phone": o.phone, "email": o.email,
                                                   "address": o.full_address},
                "items": [{"name": i.product_name, "quantity": i.quantity, "amount": str(i.line_total)} for i in o.items.all()],
            }
            for o in orders
        ],
        "consents": [
            {"policy_version": c.policy_version, "method": c.get_method_display(), "accepted_at": c.accepted_at.isoformat()}
            for c in ConsentRecord.objects.filter(user=user)
        ],
    }


# ---------------------------------------------------------------------------
# ปิดบังข้อมูล (สิทธิขอลบ)
# ---------------------------------------------------------------------------
@transaction.atomic
def anonymize_user(user_id: int, *, by) -> None:
    user = User.objects.select_for_update().get(pk=user_id)
    if user.is_staff or user.is_superuser:
        raise PrivacyError("บัญชีพนักงานต้องปิดจากหน้าพนักงาน ไม่ใช่ที่นี่")

    user.username = f"deleted-{user.pk}"
    user.first_name, user.last_name, user.email = REMOVED, "", ""
    user.is_active = False
    user.set_unusable_password()
    user.save()

    member = getattr(user, "member", None)
    if member is not None:
        # เก็บรหัสสมาชิก/ผู้แนะนำ/ตำแหน่งในสายงานไว้ ไม่ให้สายงานของคนอื่นขาด
        member.phone = ""
        member.line_user_id = None
        member.line_display_name = ""
        member.line_picture_url = ""
        member.status = member.Status.SUSPENDED
        member.save()

    # ยอดเงิน/สินค้า/จังหวัดยังอยู่ (รายงานยอดขายไม่เพี้ยน) แต่ระบุตัวคนไม่ได้แล้ว
    Order.objects.filter(user=user).update(
        full_name=REMOVED, phone="", email="", address_line="", subdistrict="", district="", postcode="", note="",
        updated_at=timezone.now(),
    )
    Cart.objects.filter(user=user).delete()
    ConsentRecord.objects.filter(user=user).update(ip_address=None)

    from django.contrib.sessions.models import Session

    # ตัด session ที่ยังเปิดอยู่ (ไม่ต้องรอหมดอายุ 30 วัน)
    for s in Session.objects.filter(expire_date__gte=timezone.now()).iterator():
        if s.get_decoded().get("_auth_user_id") == str(user.pk):
            s.delete()

    audit_service.log(by, "privacy.anonymize", user, {"member": member.code if member else ""})
