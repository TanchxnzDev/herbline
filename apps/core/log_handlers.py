"""
อีเมลแจ้ง error 500 ถึงแอดมิน แบบไม่ส่งซ้ำรัว ๆ

AdminEmailHandler ของ Django ส่งทุกครั้งที่เกิด error ถ้าหน้าเดียวพังแล้วมีคนเปิด 500 ครั้ง
แอดมินจะได้ 500 อีเมล และ SMTP อาจบล็อกบัญชี จึงส่ง error แบบเดียวกันได้ครั้งเดียวต่อ 10 นาที
(error แบบเดียวกัน = ข้อความ + ไฟล์ + บรรทัดเดียวกัน)
"""
import hashlib

from django.core.cache import cache
from django.utils.log import AdminEmailHandler

THROTTLE_SECONDS = 600


class ThrottledAdminEmailHandler(AdminEmailHandler):
    def _signature(self, record) -> str:
        exc = record.exc_info[0].__name__ if record.exc_info and record.exc_info[0] else ""
        raw = f"{record.name}|{record.pathname}|{record.lineno}|{exc}|{record.getMessage()[:200]}"
        return "admin-mail:" + hashlib.sha256(raw.encode()).hexdigest()[:32]

    def emit(self, record):
        try:
            first = cache.add(self._signature(record), 1, THROTTLE_SECONDS)
        except Exception:
            # Redis ล่มเองก็เป็นเหตุให้เกิด error ได้ ยอมส่งซ้ำดีกว่าเงียบ
            first = True
        if first:
            super().emit(record)
