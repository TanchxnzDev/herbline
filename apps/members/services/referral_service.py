"""
ลิงก์ Affiliate

- ลิงก์ของสมาชิก: <หน้าใดก็ได้>?ref=<รหัสสมาชิก>
- คนที่เข้าผ่านลิงก์จะถูกจำรหัสผู้แนะนำไว้ใน session (ReferralMiddleware)
  แล้วนำไปใช้ตอนสมัครสมาชิก (sponsor) และตอนสั่งซื้อ (Order.referrer_code)
"""
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from django.conf import settings

SESSION_KEY = "ref"


def remember_ref(request, code: str) -> None:
    code = (code or "").strip()[:30]
    if not code:
        return
    # สมาชิกแนะนำตัวเองไม่นับ
    member = getattr(request.user, "member", None) if request.user.is_authenticated else None
    if member is not None and member.code.lower() == code.lower():
        return
    request.session[SESSION_KEY] = code


def current_ref(request) -> str:
    return request.session.get(SESSION_KEY, "")


def affiliate_url(path: str, member_code: str) -> str:
    """ลิงก์เต็มพร้อม ?ref= สำหรับคัดลอกไปแชร์"""
    base = settings.SITE_URL.rstrip("/")
    parts = urlsplit(path)
    query = dict(parse_qsl(parts.query))
    query["ref"] = member_code
    return base + urlunsplit(("", "", parts.path, urlencode(query), ""))
