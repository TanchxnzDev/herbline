"""
ตัวกลางเชื่อมผู้ให้บริการรับชำระเงิน

ทุก method ในนี้เรียก API ภายนอก -> ต้องเรียกจาก Celery task เท่านั้น
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from django.conf import settings
from django.utils.module_loading import import_string


@dataclass
class ChargeResult:
    charge_id: str
    status: str  # ใช้ค่าเดียวกับ Payment.Status
    qr_image_bytes: bytes | None = None
    qr_image_ext: str = ".svg"
    authorize_uri: str = ""
    expires_at: datetime | None = None
    failure_message: str = ""
    raw: dict = field(default_factory=dict)


class PaymentGatewayError(Exception):
    pass


class PaymentGateway:
    name = "base"

    def create_promptpay_charge(self, *, amount: Decimal, reference: str, return_uri: str) -> ChargeResult:
        raise NotImplementedError

    def create_card_charge(self, *, amount: Decimal, reference: str, token: str, return_uri: str) -> ChargeResult:
        raise NotImplementedError

    def retrieve_charge(self, charge_id: str) -> ChargeResult:
        raise NotImplementedError


def to_satang(amount: Decimal) -> int:
    return int((amount * 100).quantize(Decimal("1")))


GATEWAYS = {
    "mock": "apps.orders.payments.mock.MockGateway",
    "omise": "apps.orders.payments.omise.OmiseGateway",
}


def get_gateway(name: str | None = None) -> PaymentGateway:
    key = name or settings.PAYMENT_GATEWAY
    if key not in GATEWAYS:
        raise PaymentGatewayError(f"ไม่รู้จัก payment gateway: {key}")
    return import_string(GATEWAYS[key])()
