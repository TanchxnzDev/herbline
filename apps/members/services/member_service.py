"""สมัครสมาชิก / ผูก LINE / หาผู้แนะนำ"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass

from django.contrib.auth import get_user_model
from django.db import transaction

from apps.members.models import Member

User = get_user_model()

CODE_OFFSET = 100000  # รหัสสมาชิก = 100000 + ลำดับ (เช่น 100001)


class RegistrationError(Exception):
    pass


def normalize_phone(phone: str) -> str:
    return re.sub(r"\D", "", phone or "")


def find_sponsor(code: str | None) -> Member | None:
    """ผู้แนะนำต้องเป็นสมาชิกที่ยังใช้งานอยู่ (ไม่สนตัวพิมพ์เล็ก/ใหญ่)"""
    code = (code or "").strip()
    if not code:
        return None
    return Member.objects.filter(code__iexact=code, status=Member.Status.ACTIVE).only("id", "code", "path", "depth").first()


def _finalize(member: Member, sponsor: Member | None) -> Member:
    """ตั้งรหัสสมาชิก + path สายงาน หลังได้ pk แล้ว"""
    member.code = str(CODE_OFFSET + member.pk)
    member.path = f"{sponsor.path if sponsor else '/'}{member.pk}/"
    member.depth = sponsor.depth + 1 if sponsor else 0
    member.save(update_fields=["code", "path", "depth"])
    # ใช้รหัสสมาชิกเป็น username (ล็อกอินด้วยรหัสสมาชิกได้เหมือนระบบเดิม)
    User.objects.filter(pk=member.user_id).update(username=member.code)
    member.user.username = member.code
    return member


@transaction.atomic
def register_member(
    *, first_name: str, last_name: str, email: str, phone: str, password: str, sponsor_code: str = ""
) -> Member:
    phone = normalize_phone(phone)
    email = (email or "").strip().lower()
    if Member.objects.filter(phone=phone).exists():
        raise RegistrationError("เบอร์โทรศัพท์นี้สมัครสมาชิกแล้ว")
    if email and User.objects.filter(email__iexact=email).exists():
        raise RegistrationError("อีเมลนี้สมัครสมาชิกแล้ว")
    sponsor = find_sponsor(sponsor_code)
    if sponsor_code and sponsor is None:
        raise RegistrationError("ไม่พบรหัสผู้แนะนำนี้")

    user = User(username=f"tmp-{uuid.uuid4().hex[:20]}", first_name=first_name.strip(), last_name=last_name.strip(), email=email)
    user.set_password(password)
    user.save()
    member = Member.objects.create(user=user, phone=phone, sponsor=sponsor)
    return _finalize(member, sponsor)


@dataclass
class LineProfile:
    user_id: str
    display_name: str
    picture_url: str = ""
    email: str = ""


@transaction.atomic
def get_or_create_line_member(profile: LineProfile, *, sponsor_code: str = "") -> tuple[Member, bool]:
    """ล็อกอินด้วย LINE: เคยผูกแล้วใช้บัญชีเดิม, ยังไม่เคย -> สร้างสมาชิกใหม่ (ไม่มีรหัสผ่าน)"""
    member = Member.objects.select_related("user").filter(line_user_id=profile.user_id).first()
    if member is not None:
        if member.line_display_name != profile.display_name or member.line_picture_url != profile.picture_url:
            member.line_display_name = profile.display_name
            member.line_picture_url = profile.picture_url
            member.save(update_fields=["line_display_name", "line_picture_url", "updated_at"])
        return member, False

    sponsor = find_sponsor(sponsor_code)
    email = profile.email.lower() if profile.email and not User.objects.filter(email__iexact=profile.email).exists() else ""
    user = User(username=f"tmp-{uuid.uuid4().hex[:20]}", first_name=profile.display_name[:150], email=email)
    user.set_unusable_password()
    user.save()
    member = Member.objects.create(
        user=user,
        sponsor=sponsor,
        line_user_id=profile.user_id,
        line_display_name=profile.display_name[:150],
        line_picture_url=profile.picture_url,
    )
    return _finalize(member, sponsor), True


@transaction.atomic
def link_line(member: Member, profile: LineProfile) -> None:
    other = Member.objects.filter(line_user_id=profile.user_id).exclude(pk=member.pk).first()
    if other is not None:
        raise RegistrationError("บัญชี LINE นี้ผูกกับสมาชิกคนอื่นแล้ว")
    member.line_user_id = profile.user_id
    member.line_display_name = profile.display_name[:150]
    member.line_picture_url = profile.picture_url
    member.save(update_fields=["line_user_id", "line_display_name", "line_picture_url", "updated_at"])


@transaction.atomic
def update_profile(member: Member, *, first_name: str, last_name: str, email: str, phone: str) -> None:
    phone = normalize_phone(phone)
    if phone and Member.objects.filter(phone=phone).exclude(pk=member.pk).exists():
        raise RegistrationError("เบอร์โทรศัพท์นี้ถูกใช้แล้ว")
    if email and User.objects.filter(email__iexact=email).exclude(pk=member.user_id).exists():
        raise RegistrationError("อีเมลนี้ถูกใช้แล้ว")
    User.objects.filter(pk=member.user_id).update(first_name=first_name, last_name=last_name, email=email.lower())
    member.phone = phone
    member.save(update_fields=["phone", "updated_at"])
