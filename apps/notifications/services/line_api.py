"""
เรียก LINE Messaging API (ใช้ใน Celery task เท่านั้น จึงใช้ requests แบบ sync)

เอกสาร: https://developers.line.biz/en/reference/messaging-api/
- push เข้ากลุ่มนับโควตาตามจำนวนสมาชิกในกลุ่ม ส่วน reply (ตอบ webhook) ไม่นับ
- X-Line-Retry-Key: ส่งซ้ำด้วย key เดิมแล้ว LINE จะไม่ส่งข้อความซ้ำ (ตอบ 409 ถ้าเคยรับไปแล้ว)
"""
import base64
import hashlib
import hmac
from dataclasses import dataclass

import requests
from django.conf import settings

API = "https://api.line.me/v2/bot"
TIMEOUT = (5, 15)


@dataclass
class LineApiError(Exception):
    status: int
    detail: str

    def __str__(self) -> str:
        return f"LINE {self.status}: {self.detail}"[:500]

    @property
    def retryable(self) -> bool:
        """เครือข่ายล่ม / 5xx / ส่งถี่เกิน -> ลองใหม่ได้ ยกเว้นโควตาเดือนนี้หมด (ลองใหม่ก็ไม่ผ่าน)"""
        return self.status == 0 or self.status >= 500 or (self.status == 429 and not self.quota_exceeded)

    @property
    def quota_exceeded(self) -> bool:
        return self.status == 429 and "monthly limit" in self.detail.lower()


def is_configured() -> bool:
    return bool(settings.LINE_BOT_CHANNEL_SECRET and settings.LINE_BOT_CHANNEL_ACCESS_TOKEN)


def can_send() -> bool:
    return settings.LINE_BOT_ENABLED and is_configured()


def verify_signature(body: bytes, signature: str) -> bool:
    """ตรวจว่า webhook มาจาก LINE จริง: base64(HMAC-SHA256(channel secret, body))"""
    secret = settings.LINE_BOT_CHANNEL_SECRET
    if not secret or not signature:
        return False
    digest = hmac.new(secret.encode(), body, hashlib.sha256).digest()
    return hmac.compare_digest(base64.b64encode(digest).decode(), signature)


def _headers(extra: dict | None = None) -> dict:
    return {"Authorization": f"Bearer {settings.LINE_BOT_CHANNEL_ACCESS_TOKEN}", **(extra or {})}


def _call(method: str, path: str, *, json: dict | None = None, headers: dict | None = None) -> dict:
    try:
        resp = requests.request(method, f"{API}{path}", json=json, headers=_headers(headers), timeout=TIMEOUT)
    except requests.RequestException as exc:
        raise LineApiError(0, str(exc)) from exc
    if resp.status_code == 409 and headers and "X-Line-Retry-Key" in headers:
        return {}  # key นี้ LINE รับไปแล้ว = ข้อความถึงกลุ่มแล้ว
    if resp.status_code >= 400:
        try:
            data = resp.json()
            detail = data.get("message", "") + "".join(f" {d.get('property', '')}: {d.get('message', '')}" for d in data.get("details", []))
        except ValueError:
            detail = resp.text[:300]
        raise LineApiError(resp.status_code, detail or resp.reason)
    return resp.json() if resp.content else {}


def push(to: str, messages: list[dict], *, retry_key: str) -> None:
    _call("POST", "/message/push", json={"to": to, "messages": messages}, headers={"X-Line-Retry-Key": retry_key})


def reply(reply_token: str, messages: list[dict]) -> None:
    _call("POST", "/message/reply", json={"replyToken": reply_token, "messages": messages})


def group_summary(group_id: str) -> dict:
    return _call("GET", f"/group/{group_id}/summary")


def group_member_count(group_id: str) -> int:
    return int(_call("GET", f"/group/{group_id}/members/count").get("count", 0))


def leave_group(group_id: str) -> None:
    _call("POST", f"/group/{group_id}/leave")


def quota() -> dict:
    """{'limit': 300 หรือ None (ไม่จำกัด), 'used': จำนวนที่ใช้เดือนนี้}"""
    q = _call("GET", "/message/quota")
    used = _call("GET", "/message/quota/consumption").get("totalUsage", 0)
    return {"limit": q.get("value") if q.get("type") == "limited" else None, "used": int(used)}
