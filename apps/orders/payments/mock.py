"""
Gateway จำลอง สำหรับพัฒนาในเครื่อง (ยังไม่มีคีย์ Omise)

- PromptPay: สร้าง QR ตัวอย่าง (ไม่ใช่ QR จ่ายเงินจริง) และรอให้กดปุ่ม "จำลองการชำระเงิน"
- ห้ามใช้บน production (settings ตรวจไว้แล้ว)
"""
import uuid
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from .base import ChargeResult, PaymentGateway

# ใช้ชื่อขึ้นต้น mock_ เพื่อแยกจาก charge จริง
_MOCK_QR_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 240" width="240" height="240">
<rect width="240" height="240" fill="#fff"/><rect x="20" y="20" width="200" height="200" fill="none" stroke="#131922" stroke-width="4" stroke-dasharray="8 6"/>
<text x="120" y="112" text-anchor="middle" font-family="sans-serif" font-size="18" fill="#131922">QR ทดสอบ</text>
<text x="120" y="140" text-anchor="middle" font-family="sans-serif" font-size="12" fill="#50555E">{amount} บาท</text>
</svg>"""


class MockGateway(PaymentGateway):
    name = "mock"
    # charge ที่ "ชำระแล้ว" เก็บในหน่วยความจำของ process ไม่ได้ (Celery คนละ process)
    # จึงให้ view จำลองการจ่ายเปลี่ยนสถานะ Payment ในฐานข้อมูลโดยตรง

    def create_promptpay_charge(self, *, amount: Decimal, reference: str, return_uri: str) -> ChargeResult:
        return ChargeResult(
            charge_id=f"mock_{uuid.uuid4().hex[:16]}",
            status="awaiting",
            qr_image_bytes=_MOCK_QR_SVG.format(amount=f"{amount:,.2f}").encode(),
            qr_image_ext=".svg",
            expires_at=timezone.now() + timedelta(minutes=15),
            raw={"mock": True, "reference": reference},
        )

    def create_card_charge(self, *, amount: Decimal, reference: str, token: str, return_uri: str) -> ChargeResult:
        return ChargeResult(charge_id=f"mock_{uuid.uuid4().hex[:16]}", status="successful", raw={"mock": True})

    def retrieve_charge(self, charge_id: str) -> ChargeResult:
        # สถานะจริงของ mock อยู่ในฐานข้อมูลแล้ว (ดู view simulate_payment)
        return ChargeResult(charge_id=charge_id, status="awaiting", raw={"mock": True})
