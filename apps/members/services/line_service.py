"""
LINE Login (OAuth 2.1 / OpenID Connect)
https://developers.line.biz/en/docs/line-login/integrate-line-login/

เรียก API ของ LINE ใน async view ด้วย httpx (ผู้ใช้ต้องรอผลก่อนล็อกอินได้ จึงไม่ส่งเข้า Celery)
"""
from __future__ import annotations

import secrets
from urllib.parse import urlencode

import httpx
from django.conf import settings
from django.urls import reverse

from .member_service import LineProfile

AUTHORIZE_URL = "https://access.line.me/oauth2/v2.1/authorize"
TOKEN_URL = "https://api.line.me/oauth2/v2.1/token"
VERIFY_URL = "https://api.line.me/oauth2/v2.1/verify"
STATE_KEY = "line_oauth"
_TIMEOUT = httpx.Timeout(10.0)


class LineLoginError(Exception):
    pass


def is_configured() -> bool:
    return bool(settings.LINE_CHANNEL_ID and settings.LINE_CHANNEL_SECRET)


def redirect_uri() -> str:
    return settings.SITE_URL.rstrip("/") + reverse("members:line_callback")


def build_authorize_url() -> tuple[str, dict]:
    """คืน URL หน้า LINE และค่า state/nonce ที่ต้องเก็บใน session (กันการปลอม callback)"""
    state = {"state": secrets.token_urlsafe(24), "nonce": secrets.token_urlsafe(24)}
    query = urlencode({
        "response_type": "code",
        "client_id": settings.LINE_CHANNEL_ID,
        "redirect_uri": redirect_uri(),
        "state": state["state"],
        "nonce": state["nonce"],
        "scope": "profile openid email",
        "bot_prompt": "normal",  # เสนอให้เพิ่มเพื่อน LINE OA ของร้าน
    })
    return f"{AUTHORIZE_URL}?{query}", state


async def fetch_profile(code: str, nonce: str) -> LineProfile:
    """แลก code เป็น token แล้วให้ LINE ตรวจ id_token (ตรวจลายเซ็น + nonce + อายุ ให้แล้ว)"""
    async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
        try:
            token = await client.post(TOKEN_URL, data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri(),
                "client_id": settings.LINE_CHANNEL_ID,
                "client_secret": settings.LINE_CHANNEL_SECRET,
            })
            if token.status_code != 200:
                raise LineLoginError("LINE ไม่ยืนยันการเข้าสู่ระบบ กรุณาลองใหม่")
            id_token = token.json().get("id_token")
            verify = await client.post(VERIFY_URL, data={
                "id_token": id_token, "client_id": settings.LINE_CHANNEL_ID, "nonce": nonce,
            })
        except httpx.HTTPError as exc:
            raise LineLoginError("เชื่อมต่อ LINE ไม่ได้ กรุณาลองใหม่") from exc
    if verify.status_code != 200:
        raise LineLoginError("ข้อมูลจาก LINE ไม่ถูกต้อง")
    data = verify.json()
    return LineProfile(
        user_id=data["sub"],
        display_name=data.get("name") or "สมาชิก LINE",
        picture_url=data.get("picture") or "",
        email=data.get("email") or "",
    )
