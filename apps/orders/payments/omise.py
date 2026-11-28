"""
Omise (https://docs.opn.ooo) ผ่าน REST API ตรง ๆ ด้วย requests (เรียกจาก Celery เท่านั้น)

- PromptPay: สร้าง charge พร้อม source[type]=promptpay แล้วดาวน์โหลดรูป QR มาเก็บเอง
- บัตร: รับ token ที่สร้างจาก Omise.js ฝั่ง browser (ข้อมูลบัตรไม่ผ่าน server เรา)
- ยืนยันการจ่ายเงิน: ไม่เชื่อข้อมูลใน webhook ตรง ๆ แต่ดึง charge จาก API อีกครั้งเสมอ
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

import requests
from django.conf import settings

from .base import ChargeResult, PaymentGateway, PaymentGatewayError, to_satang

API = "https://api.omise.co"
_TIMEOUT = 20

_STATUS = {"successful": "successful", "failed": "failed", "expired": "expired", "reversed": "failed"}


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class OmiseGateway(PaymentGateway):
    name = "omise"

    def __init__(self):
        if not settings.OMISE_SECRET_KEY:
            raise PaymentGatewayError("ยังไม่ได้ตั้งค่า OMISE_SECRET_KEY")
        self.session = requests.Session()
        self.session.auth = (settings.OMISE_SECRET_KEY, "")

    def _request(self, method: str, path: str, **kwargs) -> dict:
        try:
            resp = self.session.request(method, API + path, timeout=_TIMEOUT, **kwargs)
        except requests.RequestException as exc:
            raise PaymentGatewayError(f"เชื่อมต่อ Omise ไม่ได้: {exc}") from exc
        data = resp.json() if resp.content else {}
        if resp.status_code >= 400 or data.get("object") == "error":
            raise PaymentGatewayError(data.get("message") or f"Omise HTTP {resp.status_code}")
        return data

    def _to_result(self, data: dict) -> ChargeResult:
        status = _STATUS.get(data.get("status"), "awaiting" if data.get("status") == "pending" else "pending")
        return ChargeResult(
            charge_id=data["id"],
            status=status,
            authorize_uri=data.get("authorize_uri") or "",
            expires_at=_parse_dt(data.get("expires_at")),
            failure_message=data.get("failure_message") or "",
            raw={k: data.get(k) for k in ("id", "status", "amount", "currency", "paid", "failure_code", "expires_at")},
        )

    def create_promptpay_charge(self, *, amount: Decimal, reference: str, return_uri: str) -> ChargeResult:
        data = self._request("POST", "/charges", data={
            "amount": to_satang(amount),
            "currency": "thb",
            "source[type]": "promptpay",
            "description": reference,
            "metadata[order]": reference,
            "return_uri": return_uri,
        })
        result = self._to_result(data)
        qr_uri = (((data.get("source") or {}).get("scannable_code") or {}).get("image") or {}).get("download_uri")
        if qr_uri:
            # ดาวน์โหลด QR มาเก็บเอง หน้าเว็บจะได้ไม่ต้องโหลดรูปจากโดเมนอื่น
            qr = self.session.get(qr_uri, timeout=_TIMEOUT)
            if qr.ok:
                result.qr_image_bytes = qr.content
                result.qr_image_ext = ".png" if "png" in qr.headers.get("Content-Type", "") else ".svg"
        return result

    def create_card_charge(self, *, amount: Decimal, reference: str, token: str, return_uri: str) -> ChargeResult:
        data = self._request("POST", "/charges", data={
            "amount": to_satang(amount),
            "currency": "thb",
            "card": token,
            "description": reference,
            "metadata[order]": reference,
            "return_uri": return_uri,  # ใช้เมื่อธนาคารต้องยืนยัน 3-D Secure
        })
        return self._to_result(data)

    def retrieve_charge(self, charge_id: str) -> ChargeResult:
        return self._to_result(self._request("GET", f"/charges/{charge_id}"))
