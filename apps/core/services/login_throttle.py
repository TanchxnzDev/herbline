"""
กันเดารหัสผ่าน (brute force) ด้วยการนับครั้งที่ทำผิดใน cache

นับ 2 แบบพร้อมกัน:
- ต่อบัญชี (ชื่อที่พิมพ์เข้ามา): กันคนเดารหัสของบัญชีเดียว แม้จะสลับ IP ไปเรื่อย ๆ
- ต่อ IP: กันคนเดียวไล่ลองหลายบัญชี (password spraying)

ใช้ cache ของ Django: production เป็น Redis (ทุก worker เห็นตัวนับเดียวกัน)
dev ที่ไม่มี Redis เป็น locmem ซึ่งนับแยกต่อ process ก็พอสำหรับทดสอบ

คีย์ใน cache เก็บเป็น hash ไม่เก็บชื่อผู้ใช้/อีเมลตรง ๆ (ไม่ให้ข้อมูลส่วนบุคคลไปค้างใน Redis)
"""
import hashlib
import logging
import math
import time

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger("security")


def client_ip(request) -> str:
    """
    IP จริงของผู้ใช้
    หลัง Nginx ต้องอ่านจาก X-Forwarded-For แต่ header นี้ผู้ใช้ปลอมได้
    จึงนับจากขวาตามจำนวน proxy ที่เราตั้งเอง (TRUSTED_PROXY_COUNT) ไม่เชื่อค่าซ้ายสุด
    """
    proxies = getattr(settings, "TRUSTED_PROXY_COUNT", 0)
    if proxies > 0:
        chain = [p.strip() for p in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if p.strip()]
        if len(chain) >= proxies:
            return chain[-proxies]
    return request.META.get("REMOTE_ADDR", "") or "unknown"


def _key(scope: str, kind: str, value: str) -> str:
    digest = hashlib.sha256(value.strip().lower().encode()).hexdigest()[:32]
    return f"throttle:{scope}:{kind}:{digest}"


class Throttle:
    """
    หน้าต่างเวลาคงที่: ทำผิดครบ limit ภายใน window วินาที -> ล็อก lockout วินาที
    scope แยกตัวนับของแต่ละหน้า (login กับ password_reset ไม่ปนกัน)
    """

    def __init__(self, scope: str, limit_per_id: int, limit_per_ip: int, window: int, lockout: int):
        self.scope = scope
        self.limits = {"id": limit_per_id, "ip": limit_per_ip}
        self.window = window
        self.lockout = lockout

    def _keys(self, request, ident: str) -> dict[str, str]:
        keys = {"ip": _key(self.scope, "ip", client_ip(request))}
        if ident:
            keys["id"] = _key(self.scope, "id", ident)
        return keys

    def locked_for(self, request, ident: str) -> int:
        """เหลือเวลาล็อกกี่วินาที (0 = ไม่ถูกล็อก)"""
        now = time.time()
        locks = cache.get_many([k + ":lock" for k in self._keys(request, ident).values()])
        return max((math.ceil(until - now) for until in locks.values()), default=0)

    def hit(self, request, ident: str) -> int:
        """
        นับ 1 ครั้ง (ทำผิด หรือส่งคำขอ) คืนเวลาล็อกถ้าครั้งนี้ทำให้ถูกล็อก
        cache.add + incr เป็น atomic บน Redis: หลาย worker นับพร้อมกันก็ไม่หาย
        """
        locked = 0
        for kind, key in self._keys(request, ident).items():
            cache.add(key, 0, self.window)
            try:
                count = cache.incr(key)
            except ValueError:  # คีย์หมดอายุระหว่าง add กับ incr
                cache.set(key, 1, self.window)
                count = 1
            if count >= self.limits[kind]:
                cache.set(key + ":lock", time.time() + self.lockout, self.lockout)
                cache.delete(key)
                locked = self.lockout
                logger.warning("throttle locked scope=%s kind=%s ip=%s", self.scope, kind, client_ip(request))
        return locked

    def reset(self, request, ident: str) -> None:
        """ล็อกอินสำเร็จ: ล้างตัวนับของบัญชีนั้น (ไม่ล้างของ IP กันคนที่รู้รหัสบัญชีตัวเองมาล้างตัวนับ)"""
        if ident:
            key = _key(self.scope, "id", ident)
            cache.delete_many([key, key + ":lock"])


def login_throttle() -> Throttle:
    return Throttle(
        "login",
        limit_per_id=settings.LOGIN_MAX_FAILURES_PER_ACCOUNT,
        limit_per_ip=settings.LOGIN_MAX_FAILURES_PER_IP,
        window=settings.LOGIN_FAILURE_WINDOW,
        lockout=settings.LOGIN_LOCKOUT_SECONDS,
    )


def password_reset_throttle() -> Throttle:
    # ขอรีเซ็ตได้ไม่เกิน 3 ครั้ง/อีเมล และ 10 ครั้ง/IP ต่อชั่วโมง (กันใช้เว็บเราส่งอีเมลสแปม)
    return Throttle("password_reset", limit_per_id=3, limit_per_ip=10, window=3600, lockout=3600)


def wait_message(seconds: int) -> str:
    minutes = max(1, math.ceil(seconds / 60))
    return f"ลองผิดหลายครั้งเกินไป กรุณาลองใหม่ในอีก {minutes} นาที"
