"""
ใบเสร็จรับเงิน / ใบกำกับภาษี / ใบลดหนี้

หลักที่ต้องรักษา (ตามที่สรรพากรตรวจ):
- เลขที่เอกสารเรียงต่อเนื่อง ไม่ข้าม ไม่ซ้ำ แยกตามประเภทและปี
- ออกแล้วห้ามแก้หรือลบ ถ้าผิดให้ยกเลิกแล้วออกใบใหม่ / ออกใบลดหนี้
- เก็บข้อมูลผู้ขาย ผู้ซื้อ และรายการสินค้า "ณ วันที่ออก" (แก้ชื่อบริษัท/สินค้าทีหลัง เอกสารเก่าไม่เปลี่ยน)
- ต้องเก็บไว้อย่างน้อย 5 ปี จึงใช้ on_delete=PROTECT กับคำสั่งซื้อ
"""
from decimal import Decimal

from django.conf import settings
from django.db import models

from apps.core.models import TimeStampedModel


class CompanyProfile(models.Model):
    """ข้อมูลผู้ขายที่พิมพ์บนเอกสาร (มีแถวเดียว แก้ได้ในหลังบ้าน)"""

    legal_name = models.CharField("ชื่อนิติบุคคล / ผู้ประกอบการ", max_length=255)
    tax_id = models.CharField("เลขประจำตัวผู้เสียภาษี", max_length=13, blank=True)
    branch = models.CharField("สาขา", max_length=100, default="สำนักงานใหญ่")
    address = models.TextField("ที่อยู่")
    phone = models.CharField("โทรศัพท์", max_length=100, blank=True)
    email = models.EmailField("อีเมล", blank=True)
    vat_registered = models.BooleanField(
        "จดทะเบียนภาษีมูลค่าเพิ่ม", default=False,
        help_text="เปิด = ออกใบเสร็จรับเงิน/ใบกำกับภาษีอย่างย่อ และออกใบกำกับภาษีเต็มรูปได้",
    )
    vat_rate = models.DecimalField("อัตรา VAT (%)", max_digits=4, decimal_places=2, default=Decimal("7.00"))

    class AutoDocument(models.TextChoices):
        RECEIPT = "receipt", "ใบเสร็จรับเงิน"
        DELIVERY_NOTE = "delivery_note", "ใบส่งสินค้าชั่วคราว (ไม่แยก VAT)"

    auto_document = models.CharField(
        "เอกสารที่ออกให้อัตโนมัติเมื่อชำระเงิน", max_length=20, choices=AutoDocument.choices,
        default=AutoDocument.RECEIPT,
        help_text="ใบกำกับภาษีเต็มรูปออกให้เฉพาะลูกค้าที่ขอ จากหน้าคำสั่งซื้อในหลังบ้าน",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "ข้อมูลบริษัท"
        verbose_name_plural = "ข้อมูลบริษัท"

    def __str__(self) -> str:
        return self.legal_name


class DocumentSequence(models.Model):
    """ตัวนับเลขที่เอกสาร ล็อกแถวด้วย select_for_update ตอนออกเลข (กันเลขซ้ำ/ข้ามเมื่อจ่ายพร้อมกันหลายคน)"""

    doc_type = models.CharField(max_length=20)
    year = models.PositiveIntegerField()
    last_number = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["doc_type", "year"], name="uniq_doc_sequence")]

    def __str__(self) -> str:
        return f"{self.doc_type} {self.year}: {self.last_number}"


class TaxDocument(TimeStampedModel):
    class Type(models.TextChoices):
        RECEIPT = "receipt", "ใบเสร็จรับเงิน"
        TAX_INVOICE = "tax_invoice", "ใบกำกับภาษีเต็มรูป"
        CREDIT_NOTE = "credit_note", "ใบลดหนี้"
        DELIVERY_NOTE = "delivery_note", "ใบส่งสินค้าชั่วคราว"

    PREFIX = {Type.RECEIPT: "RC", Type.TAX_INVOICE: "TX", Type.CREDIT_NOTE: "CN", Type.DELIVERY_NOTE: "DN"}

    doc_type = models.CharField("ประเภท", max_length=20, choices=Type.choices)
    number = models.CharField("เลขที่", max_length=30, unique=True)
    order = models.ForeignKey("orders.Order", on_delete=models.PROTECT, related_name="tax_documents")
    issued_at = models.DateTimeField("วันที่ออก")
    # ใบลดหนี้อ้างถึงใบเดิม / ใบกำกับเต็มรูปอ้างถึงใบเสร็จอย่างย่อที่ถูกแทน
    reference = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    reason = models.CharField("เหตุผล", max_length=255, blank=True)

    # ข้อมูล ณ วันที่ออก
    title = models.CharField("ชื่อเอกสาร", max_length=100)
    seller = models.JSONField()
    buyer = models.JSONField()
    lines = models.JSONField()
    vat_registered = models.BooleanField()
    vat_rate = models.DecimalField(max_digits=4, decimal_places=2)
    subtotal = models.DecimalField("ราคาสินค้า", max_digits=12, decimal_places=2)
    shipping_fee = models.DecimalField("ค่าจัดส่ง", max_digits=10, decimal_places=2)
    total = models.DecimalField("ยอดรวม", max_digits=12, decimal_places=2)
    amount_before_vat = models.DecimalField("มูลค่าก่อน VAT", max_digits=12, decimal_places=2)
    vat_amount = models.DecimalField("ภาษีมูลค่าเพิ่ม", max_digits=12, decimal_places=2)

    # ยกเลิก = เก็บไว้ตามเดิม แค่ทำเครื่องหมาย (ห้ามลบ)
    cancelled_at = models.DateTimeField("ยกเลิกเมื่อ", null=True, blank=True)
    cancel_reason = models.CharField("เหตุผลที่ยกเลิก", max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        verbose_name = "เอกสารการเงิน"
        verbose_name_plural = "เอกสารการเงิน"
        ordering = ["-issued_at", "-id"]
        indexes = [models.Index(fields=["doc_type", "-issued_at"]), models.Index(fields=["order", "doc_type"])]

    def __str__(self) -> str:
        return self.number

    @property
    def is_cancelled(self) -> bool:
        return self.cancelled_at is not None
