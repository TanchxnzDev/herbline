"""
ออกเอกสารการเงิน: ใบเสร็จหรือใบส่งสินค้าชั่วคราว (อัตโนมัติเมื่อชำระเงิน), ใบกำกับภาษีเต็มรูป (เมื่อลูกค้าขอ), ใบลดหนี้ (เมื่อยกเลิกหลังชำระ)

ทุกฟังก์ชันทำใน transaction เดียวกับการออกเลขที่ ถ้าบันทึกเอกสารไม่สำเร็จ เลขที่จะไม่ถูกใช้ (ไม่มีเลขข้าม)
"""
import re
from decimal import ROUND_HALF_UP, Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.billing.models import CompanyProfile, DocumentSequence, TaxDocument
from apps.core.context_processors import SITE_CONTACT
from apps.orders.models import Order

T = TaxDocument.Type
CENT = Decimal("0.01")
PAID_STATUSES = {Order.Status.PAID, Order.Status.PREPARING, Order.Status.SHIPPED, Order.Status.COMPLETED}


class DocumentError(Exception):
    """ข้อความที่แสดงให้พนักงานเห็นได้"""


# ---------------------------------------------------------------------------
# ข้อมูลบริษัท
# ---------------------------------------------------------------------------
def get_company() -> CompanyProfile:
    """มีแถวเดียว ถ้ายังไม่เคยตั้ง สร้างจากข้อมูลติดต่อของเว็บไว้ก่อน (ต้องให้หมอภัทร์ยืนยันชื่อและเลขผู้เสียภาษีจริง)"""
    from django.conf import settings

    company = CompanyProfile.objects.order_by("id").first()
    if company is None:
        company = CompanyProfile.objects.create(
            legal_name=settings.SITE_NAME, address=SITE_CONTACT["address"],
            phone=", ".join(SITE_CONTACT["phones"]), email=SITE_CONTACT["email"],
        )
    return company


def update_company(**data) -> CompanyProfile:
    company = get_company()
    for field, value in data.items():
        setattr(company, field, value)
    company.full_clean()
    company.save()
    return company


# ---------------------------------------------------------------------------
# ตัวช่วย
# ---------------------------------------------------------------------------
def valid_tax_id(tax_id: str) -> bool:
    """เลขประจำตัวผู้เสียภาษี 13 หลัก ตรวจหลักสุดท้ายตามสูตรของกรมสรรพากร"""
    if not re.fullmatch(r"\d{13}", tax_id or ""):
        return False
    total = sum(int(d) * (13 - i) for i, d in enumerate(tax_id[:12]))
    return (11 - total % 11) % 10 == int(tax_id[12])


def split_vat(total: Decimal, rate: Decimal) -> tuple[Decimal, Decimal]:
    """ราคาขายรวม VAT แล้ว: แยกเป็น (มูลค่าก่อน VAT, VAT) ปัดเศษสตางค์ครั้งเดียวที่ยอด VAT"""
    vat = (total * rate / (Decimal("100") + rate)).quantize(CENT, rounding=ROUND_HALF_UP)
    return total - vat, vat


def _next_number(doc_type: str, when) -> str:
    year = timezone.localtime(when).year
    try:
        with transaction.atomic():
            DocumentSequence.objects.get_or_create(doc_type=doc_type, year=year)
    except IntegrityError:  # อีก request สร้างแถวของปีนี้พร้อมกัน ใช้แถวนั้นต่อ
        pass
    seq = DocumentSequence.objects.select_for_update().get(doc_type=doc_type, year=year)
    seq.last_number += 1
    seq.save(update_fields=["last_number"])
    return f"{TaxDocument.PREFIX[doc_type]}{year}-{seq.last_number:06d}"


def _seller(company: CompanyProfile) -> dict:
    return {
        "name": company.legal_name, "tax_id": company.tax_id, "branch": company.branch,
        "address": company.address, "phone": company.phone, "email": company.email,
    }


def _buyer_from_order(order: Order) -> dict:
    return {"name": order.full_name, "tax_id": "", "branch": "", "address": order.full_address, "phone": order.phone}


def _lines(order: Order) -> list[dict]:
    lines = [
        {"name": i.product_name, "sku": i.sku, "quantity": i.quantity,
         "unit_price": str(i.unit_price), "amount": str(i.line_total)}
        for i in order.items.all()
    ]
    if order.shipping_fee:
        lines.append({"name": "ค่าจัดส่ง", "sku": "", "quantity": 1,
                      "unit_price": str(order.shipping_fee), "amount": str(order.shipping_fee)})
    return lines


def _create(order: Order, doc_type: str, *, title: str, buyer: dict, company: CompanyProfile,
            user=None, reference: TaxDocument | None = None, reason: str = "", show_vat: bool = True) -> TaxDocument:
    now = timezone.now()
    show_vat = show_vat and company.vat_registered
    rate = company.vat_rate if show_vat else Decimal("0")
    before_vat, vat = split_vat(order.total, rate)
    return TaxDocument.objects.create(
        doc_type=doc_type, number=_next_number(doc_type, now), order=order, issued_at=now,
        reference=reference, reason=reason, title=title,
        seller=_seller(company), buyer=buyer, lines=_lines(order),
        vat_registered=show_vat, vat_rate=rate,
        subtotal=order.subtotal, shipping_fee=order.shipping_fee, total=order.total,
        amount_before_vat=before_vat, vat_amount=vat,
        created_by=user if getattr(user, "is_authenticated", False) else None,
    )


def _active(order: Order, doc_type: str) -> TaxDocument | None:
    return order.tax_documents.filter(doc_type=doc_type, cancelled_at__isnull=True).first()


def _lock_order(order_id: int) -> Order:
    # ล็อกคำสั่งซื้อไว้ กันออกเอกสารซ้ำเมื่อ webhook กับพนักงานกดพร้อมกัน
    return Order.objects.select_for_update().get(pk=order_id)


# ---------------------------------------------------------------------------
# ออกเอกสาร
# ---------------------------------------------------------------------------
@transaction.atomic
def issue_receipt(order_id: int, *, user=None) -> TaxDocument:
    """
    เอกสารอัตโนมัติของคำสั่งซื้อที่ชำระแล้ว เรียกซ้ำได้ (คืนใบเดิม)
    ตามที่ตั้งในข้อมูลบริษัท: ใบเสร็จรับเงิน หรือใบส่งสินค้าชั่วคราว (ไม่แยก VAT ใบกำกับภาษีออกเมื่อลูกค้าขอ)
    """
    order = _lock_order(order_id)
    # เก็บเงินปลายทาง: สถานะเตรียม/ส่งแล้วแต่ยังไม่ได้เงิน จึงดูที่ paid_at ด้วย
    if order.status not in PAID_STATUSES or order.paid_at is None:
        raise DocumentError("ออกเอกสารได้เฉพาะคำสั่งซื้อที่ชำระเงินแล้ว")
    existing = order.tax_documents.filter(doc_type__in=[T.RECEIPT, T.TAX_INVOICE, T.DELIVERY_NOTE]).order_by("id").first()
    if existing:
        return existing
    company = get_company()
    if company.auto_document == CompanyProfile.AutoDocument.DELIVERY_NOTE:
        return _create(order, T.DELIVERY_NOTE, title="ใบส่งสินค้าชั่วคราว", buyer=_buyer_from_order(order),
                       company=company, user=user, show_vat=False)
    title = "ใบเสร็จรับเงิน/ใบกำกับภาษีอย่างย่อ" if company.vat_registered else "ใบเสร็จรับเงิน"
    return _create(order, T.RECEIPT, title=title, buyer=_buyer_from_order(order), company=company, user=user)


@transaction.atomic
def issue_tax_invoice(order_id: int, *, name: str, tax_id: str, branch: str, address: str, user) -> TaxDocument:
    """
    ใบกำกับภาษีเต็มรูปตามที่ลูกค้าขอ (ต้องจด VAT)
    ใบเสร็จอย่างย่อเดิมถูกยกเลิกและอ้างถึง เพราะห้ามใช้ทั้งสองใบกับการขายครั้งเดียวกัน
    """
    company = get_company()
    if not company.vat_registered:
        raise DocumentError("บริษัทยังไม่ได้ตั้งค่าเป็นผู้จดทะเบียน VAT จึงออกใบกำกับภาษีเต็มรูปไม่ได้")
    order = _lock_order(order_id)
    if order.status not in PAID_STATUSES:
        raise DocumentError("ออกใบกำกับภาษีได้เฉพาะคำสั่งซื้อที่ชำระเงินแล้ว")
    if _active(order, T.TAX_INVOICE):
        raise DocumentError("คำสั่งซื้อนี้มีใบกำกับภาษีเต็มรูปแล้ว")
    if order.tax_documents.filter(doc_type=T.CREDIT_NOTE).exists():
        raise DocumentError("คำสั่งซื้อนี้ออกใบลดหนี้แล้ว")
    tax_id = re.sub(r"\D", "", tax_id or "")
    if not valid_tax_id(tax_id):
        raise DocumentError("เลขประจำตัวผู้เสียภาษีไม่ถูกต้อง")
    if not name.strip() or not address.strip():
        raise DocumentError("กรุณากรอกชื่อและที่อยู่ผู้ซื้อ")

    # ใบเดิม (ใบเสร็จอย่างย่อ หรือใบส่งสินค้าชั่วคราว) ถูกแทนด้วยใบกำกับภาษี
    receipt = _active(order, T.RECEIPT) or _active(order, T.DELIVERY_NOTE)
    buyer = {"name": name.strip(), "tax_id": tax_id, "branch": branch.strip() or "สำนักงานใหญ่",
             "address": address.strip(), "phone": order.phone}
    doc = _create(order, T.TAX_INVOICE, title="ใบกำกับภาษี/ใบเสร็จรับเงิน", buyer=buyer, company=company,
                  user=user, reference=receipt, reason=f"แทนใบเสร็จ {receipt.number}" if receipt else "")
    if receipt:
        receipt.cancelled_at = timezone.now()
        receipt.cancel_reason = f"ออกใบกำกับภาษีเต็มรูป {doc.number} แทน"
        receipt.save(update_fields=["cancelled_at", "cancel_reason", "updated_at"])
    return doc


@transaction.atomic
def issue_credit_note(order_id: int, *, reason: str, user=None) -> TaxDocument | None:
    """
    ยกเลิกคำสั่งซื้อที่ชำระแล้ว: ออกใบลดหนี้เต็มจำนวน อ้างถึงใบเสร็จ/ใบกำกับที่ใช้อยู่
    ไม่ยกเลิกใบเดิม (ตามหลักบัญชี ใบเดิมยังอยู่ ใบลดหนี้เป็นตัวหักล้าง)
    คืน None ถ้าคำสั่งซื้อนี้ไม่เคยออกเอกสาร
    """
    order = Order.objects.select_for_update().get(pk=order_id)
    existing = order.tax_documents.filter(doc_type=T.CREDIT_NOTE).first()
    if existing:
        return existing
    original = _active(order, T.TAX_INVOICE) or _active(order, T.RECEIPT)
    if original is None:
        # ใบส่งสินค้าชั่วคราวไม่ใช่เอกสารภาษี ไม่ต้องออกใบลดหนี้ แค่ยกเลิก
        note = _active(order, T.DELIVERY_NOTE)
        if note:
            note.cancelled_at = timezone.now()
            note.cancel_reason = reason or "ยกเลิกคำสั่งซื้อ"
            note.save(update_fields=["cancelled_at", "cancel_reason", "updated_at"])
        return None
    company = get_company()
    return _create(order, T.CREDIT_NOTE, title="ใบลดหนี้", buyer=original.buyer, company=company, user=user,
                   reference=original, reason=reason or "ยกเลิกคำสั่งซื้อ")


# ---------------------------------------------------------------------------
# จำนวนเงินเป็นตัวอักษร (พิมพ์ในใบเสร็จ)
# ---------------------------------------------------------------------------
_DIGITS = ["", "หนึ่ง", "สอง", "สาม", "สี่", "ห้า", "หก", "เจ็ด", "แปด", "เก้า"]
_PLACES = ["", "สิบ", "ร้อย", "พัน", "หมื่น", "แสน"]


def _read_int(n: int) -> str:
    if n == 0:
        return ""
    if n >= 1_000_000:
        return _read_int(n // 1_000_000) + "ล้าน" + _read_int(n % 1_000_000)
    out = ""
    digits = str(n)
    size = len(digits)
    for i, ch in enumerate(digits):
        d = int(ch)
        place = size - i - 1
        if d == 0:
            continue
        if place == 1 and d == 1:
            out += "สิบ"
        elif place == 1 and d == 2:
            out += "ยี่สิบ"
        elif place == 0 and d == 1 and size > 1:
            out += "เอ็ด"
        else:
            out += _DIGITS[d] + _PLACES[place]
    return out


def baht_text(amount: Decimal) -> str:
    amount = Decimal(amount).quantize(CENT, rounding=ROUND_HALF_UP)
    baht, satang = divmod(int(amount * 100), 100)
    text = (_read_int(baht) or "ศูนย์") + "บาท"
    return text + (_read_int(satang) + "สตางค์" if satang else "ถ้วน")
