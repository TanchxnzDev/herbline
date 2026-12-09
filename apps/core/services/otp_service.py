"""
TOTP (RFC 6238): รหัส 6 หลัก เปลี่ยนทุก 30 วินาที ใช้กับ Google Authenticator / Microsoft Authenticator ได้
เขียนเองด้วย hmac ของ Python (สั้นและตรวจสอบได้) QR สร้างในเครื่องด้วย segno ไม่ส่ง secret ไปบริการภายนอก
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.core.models import StaffOTP

STEP = 30
DIGITS = 6
SESSION_KEY = "otp_verified_user"
_BACKUP_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # ตัด 0/o 1/l/i ที่สับสนง่าย


def _code_at(secret: str, step: int) -> str:
    key = base64.b32decode(secret.upper() + "=" * (-len(secret) % 8))
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(value % 10**DIGITS).zfill(DIGITS)


def current_code(secret: str, at: float | None = None) -> str:
    return _code_at(secret, int((at or time.time()) // STEP))


def _hash(code: str) -> str:
    return hashlib.sha256(code.replace("-", "").replace(" ", "").lower().encode()).hexdigest()


def device_for(user) -> StaffOTP | None:
    return StaffOTP.objects.filter(user=user).first()


def is_set_up(user) -> bool:
    return StaffOTP.objects.filter(user=user, confirmed_at__isnull=False).exists()


def start_setup(user) -> StaffOTP:
    """เริ่มตั้งค่า (หรือใช้ secret เดิมที่ยังไม่ยืนยัน เผื่อสแกนไปแล้ว)"""
    device, _ = StaffOTP.objects.get_or_create(
        user=user, defaults={"secret": base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")},
    )
    return device


def provisioning_uri(device: StaffOTP) -> str:
    issuer = settings.SITE_NAME
    label = quote(f"{issuer}:{device.user.get_username()}")
    return f"otpauth://totp/{label}?secret={device.secret}&issuer={quote(issuer)}&digits={DIGITS}&period={STEP}"


def qr_svg(device: StaffOTP) -> str:
    import segno

    return segno.make(provisioning_uri(device), error="m").svg_inline(scale=5, border=2)


def _check_totp(device: StaffOTP, code: str) -> int | None:
    """คืน time step ที่ตรง (ยอมเวลาคลาดเคลื่อน 30 วินาที) ถ้าไม่ตรงหรือใช้ไปแล้วคืน None"""
    code = "".join(ch for ch in code if ch.isdigit())
    if len(code) != DIGITS:
        return None
    now = int(time.time() // STEP)
    for step in (now - 1, now, now + 1):
        if step > device.last_step and hmac.compare_digest(_code_at(device.secret, step), code):
            return step
    return None


@transaction.atomic
def confirm_setup(user, code: str) -> list[str] | None:
    """ยืนยันรหัสแรก: สำเร็จคืนรหัสสำรองที่ต้องให้พนักงานเก็บไว้ (แสดงครั้งเดียว)"""
    device = StaffOTP.objects.select_for_update().get(user=user)
    step = _check_totp(device, code)
    if step is None:
        return None
    codes = ["{}-{}".format(*(("".join(secrets.choice(_BACKUP_ALPHABET) for _ in range(4))) for _ in range(2)))
             for _ in range(8)]
    device.last_step = step
    device.confirmed_at = timezone.now()
    device.backup_codes = [_hash(c) for c in codes]
    device.save(update_fields=["last_step", "confirmed_at", "backup_codes"])
    return codes


@transaction.atomic
def verify(user, code: str) -> bool:
    """รหัสจากแอป หรือรหัสสำรอง (ใช้แล้วหมดไป)"""
    device = StaffOTP.objects.select_for_update().filter(user=user, confirmed_at__isnull=False).first()
    if device is None:
        return False
    step = _check_totp(device, code)
    if step is not None:
        device.last_step = step
        device.save(update_fields=["last_step"])
        return True
    hashed = _hash(code)
    if hashed in device.backup_codes:
        device.backup_codes = [h for h in device.backup_codes if h != hashed]
        device.save(update_fields=["backup_codes"])
        return True
    return False


def mark_verified(request) -> None:
    request.session[SESSION_KEY] = request.user.pk


def is_verified(request) -> bool:
    return request.session.get(SESSION_KEY) == request.user.pk


def reset(user) -> bool:
    """ผู้ดูแลล้างให้ (เช่น พนักงานทำโทรศัพท์หาย) พนักงานจะตั้งใหม่ตอนล็อกอินครั้งถัดไป"""
    deleted, _ = StaffOTP.objects.filter(user=user).delete()
    return bool(deleted)
