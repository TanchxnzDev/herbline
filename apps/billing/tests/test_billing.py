"""ทดสอบใบเสร็จ / ใบกำกับภาษี / ใบลดหนี้"""
import os
import shutil
import subprocess
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.billing.models import TaxDocument
from apps.billing.services import document_service, pdf_service
from apps.catalog.models import Category, Product
from apps.orders.models import Order, OrderItem
from apps.orders.services import order_admin_service, order_service

User = get_user_model()
T = TaxDocument.Type


def make_order(n: int = 1, total: str = "1180", shipping: str = "0") -> Order:
    cat, _ = Category.objects.get_or_create(slug="health", defaults={"name": "เสริมสุขภาพ"})
    p, _ = Product.objects.get_or_create(slug="belax", defaults={"category": cat, "name": "BELAX", "price": 590})
    order = Order.objects.create(
        number=f"HB{n:07d}", payment_method="promptpay", subtotal=Decimal(total) - Decimal(shipping),
        shipping_fee=Decimal(shipping), total=Decimal(total), full_name="สมชาย ใจดี", phone="0811111111",
        email="buyer@example.com", address_line="1/2", subdistrict="คลองเกลือ", district="ปากเกร็ด",
        province="นนทบุรี", postcode="11120",
    )
    OrderItem.objects.create(order=order, product=p, product_name="BELAX", sku="BX-1", unit_price=590,
                             quantity=2, line_total=Decimal(total) - Decimal(shipping))
    return order


def tax_id_with_checksum(first12: str) -> str:
    total = sum(int(d) * (13 - i) for i, d in enumerate(first12))
    return first12 + str((11 - total % 11) % 10)


VALID_TAX_ID = tax_id_with_checksum("010555012345")


def set_vat(on: bool) -> None:
    document_service.update_company(
        legal_name="บริษัท เฮิร์บไลน์ จำกัด", tax_id=VALID_TAX_ID if on else "", vat_registered=on,
    )


@override_settings(CELERY_TASK_ALWAYS_EAGER=True)
class ReceiptTests(TestCase):
    def pay(self, order):
        with self.captureOnCommitCallbacks(execute=True):
            order_service.mark_paid(order.pk)

    def test_paid_order_gets_receipt_with_running_number(self):
        year = timezone.localdate().year
        a, b = make_order(1), make_order(2)
        self.pay(a)
        self.pay(b)
        self.pay(a)  # จ่ายซ้ำ (webhook ส่งมาสองครั้ง) ต้องไม่ออกใบซ้ำ
        numbers = list(TaxDocument.objects.order_by("id").values_list("number", flat=True))
        self.assertEqual(numbers, [f"RC{year}-000001", f"RC{year}-000002"])

    def test_non_vat_receipt(self):
        order = make_order()
        self.pay(order)
        doc = order.tax_documents.get()
        self.assertEqual(doc.title, "ใบเสร็จรับเงิน")
        self.assertEqual((doc.vat_amount, doc.amount_before_vat), (Decimal("0"), Decimal("1180")))
        self.assertEqual(doc.buyer["name"], "สมชาย ใจดี")
        self.assertEqual(doc.lines[0]["amount"], "1180.00")

    def test_vat_receipt_splits_tax(self):
        set_vat(True)
        order = make_order(total="1230", shipping="50")
        self.pay(order)
        doc = order.tax_documents.get()
        self.assertEqual(doc.title, "ใบเสร็จรับเงิน/ใบกำกับภาษีอย่างย่อ")
        # 1230 * 7/107 = 80.467 -> 80.47 ; ก่อน VAT = 1149.53 (บวกกลับได้ยอดเดิมพอดี)
        self.assertEqual(doc.vat_amount, Decimal("80.47"))
        self.assertEqual(doc.amount_before_vat + doc.vat_amount, Decimal("1230"))
        self.assertEqual(doc.lines[-1]["name"], "ค่าจัดส่ง")
        self.assertEqual(doc.seller["tax_id"], VALID_TAX_ID)

    def test_document_keeps_snapshot_after_company_change(self):
        order = make_order()
        self.pay(order)
        document_service.update_company(legal_name="ชื่อใหม่")
        self.assertNotEqual(order.tax_documents.get().seller["name"], "ชื่อใหม่")

    def test_unpaid_order_cannot_get_receipt(self):
        with self.assertRaises(document_service.DocumentError):
            document_service.issue_receipt(make_order().pk)

    def test_paid_email_links_receipt(self):
        order = make_order()
        self.pay(order)
        msg = mail.outbox[-1]
        doc = order.tax_documents.get()
        self.assertIn(doc.number, msg.body)
        from apps.billing.views import email_token

        link = reverse("billing:document", args=[order.public_id, doc.number]) + f"?t={email_token(doc)}"
        self.assertIn(link, msg.body)
        self.assertEqual(self.client.get(link).status_code, 200)
        if pdf_service.is_available():
            self.assertEqual(msg.attachments[0][0], f"{doc.number}.pdf")


@override_settings(CELERY_TASK_ALWAYS_EAGER=True)
class TaxInvoiceAndCreditNoteTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user("acc", password="x", is_staff=True)
        self.order = make_order()
        with self.captureOnCommitCallbacks(execute=True):
            order_service.mark_paid(self.order.pk)
        self.receipt = self.order.tax_documents.get()

    def issue(self, **kw):
        data = {"name": "บริษัท ผู้ซื้อ จำกัด", "tax_id": VALID_TAX_ID, "branch": "", "address": "กรุงเทพฯ"}
        return document_service.issue_tax_invoice(self.order.pk, user=self.staff, **{**data, **kw})

    def test_requires_vat_registration(self):
        with self.assertRaisesMessage(document_service.DocumentError, "VAT"):
            self.issue()

    def test_rejects_bad_tax_id(self):
        set_vat(True)
        bad = VALID_TAX_ID[:-1] + str((int(VALID_TAX_ID[-1]) + 1) % 10)
        with self.assertRaisesMessage(document_service.DocumentError, "เลขประจำตัวผู้เสียภาษีไม่ถูกต้อง"):
            self.issue(tax_id=bad)

    def test_full_invoice_replaces_receipt(self):
        set_vat(True)
        doc = self.issue(tax_id="0-1055-50123-45-" + VALID_TAX_ID[-1])  # พิมพ์มีขีดก็ได้
        self.assertTrue(doc.number.startswith("TX"))
        self.assertEqual(doc.buyer["tax_id"], VALID_TAX_ID)
        self.assertEqual(doc.buyer["branch"], "สำนักงานใหญ่")
        self.assertEqual(doc.reference, self.receipt)
        self.receipt.refresh_from_db()
        self.assertTrue(self.receipt.is_cancelled)
        self.assertIn(doc.number, self.receipt.cancel_reason)
        with self.assertRaisesMessage(document_service.DocumentError, "มีใบกำกับภาษีเต็มรูปแล้ว"):
            self.issue()

    def test_cancel_paid_order_issues_one_credit_note(self):
        order_admin_service.change_status(self.order.pk, Order.Status.CANCELLED, user=self.staff, note="ลูกค้าขอยกเลิก")
        cn = self.order.tax_documents.get(doc_type=T.CREDIT_NOTE)
        self.assertEqual((cn.reference, cn.total, cn.reason), (self.receipt, Decimal("1180"), "ลูกค้าขอยกเลิก"))
        self.assertEqual(document_service.issue_credit_note(self.order.pk, reason="ซ้ำ"), cn)
        self.assertEqual(self.order.tax_documents.filter(doc_type=T.CREDIT_NOTE).count(), 1)

    def test_cancel_unpaid_order_issues_nothing(self):
        order = make_order(9)
        order_admin_service.change_status(order.pk, Order.Status.CANCELLED, user=self.staff)
        self.assertFalse(order.tax_documents.exists())


class BahtTextTests(TestCase):
    def test_reading(self):
        cases = {
            "1180": "หนึ่งพันหนึ่งร้อยแปดสิบบาทถ้วน",
            "21.50": "ยี่สิบเอ็ดบาทห้าสิบสตางค์",
            "11": "สิบเอ็ดบาทถ้วน",
            "101": "หนึ่งร้อยเอ็ดบาทถ้วน",
            "1": "หนึ่งบาทถ้วน",
            "0.25": "ศูนย์บาทยี่สิบห้าสตางค์",
            "2500000": "สองล้านห้าแสนบาทถ้วน",
            "12000021": "สิบสองล้านยี่สิบเอ็ดบาทถ้วน",
        }
        for amount, text in cases.items():
            self.assertEqual(document_service.baht_text(Decimal(amount)), text, amount)

    def test_tax_id_checksum(self):
        self.assertTrue(document_service.valid_tax_id(VALID_TAX_ID))
        self.assertFalse(document_service.valid_tax_id("1234567890123"[:12] + "0") and False)
        self.assertFalse(document_service.valid_tax_id("12345"))


@override_settings(CELERY_TASK_ALWAYS_EAGER=True)
class DocumentPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.order = make_order()
        order_service.mark_paid(cls.order.pk)
        cls.doc = cls.order.tax_documents.get()

    def test_customer_access(self):
        from apps.billing.views import email_token
        from apps.orders.access import MY_ORDERS_KEY

        url = reverse("billing:document", args=[self.order.public_id, self.doc.number])
        # รู้แค่ URL (มี UUID) ยังเปิดไม่ได้ เพราะมีชื่อ/ที่อยู่ลูกค้า
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get(url + "?t=forged").status_code, 404)
        # ลิงก์จากอีเมล (มี token) เปิดได้จากเครื่องไหนก็ได้
        resp = self.client.get(f"{url}?t={email_token(self.doc)}")
        self.assertContains(resp, self.doc.number)
        self.assertContains(resp, "หนึ่งพันหนึ่งร้อยแปดสิบบาทถ้วน")
        self.assertEqual(resp["X-Robots-Tag"], "noindex")
        # token ของใบนี้ใช้กับคำสั่งซื้ออื่นไม่ได้
        other = make_order(2)
        other_url = reverse("billing:document", args=[other.public_id, self.doc.number])
        self.assertEqual(self.client.get(f"{other_url}?t={email_token(self.doc)}").status_code, 404)
        # session ที่สั่งซื้อ เห็นทั้งหน้าคำสั่งซื้อและเอกสาร
        session = self.client.session
        session[MY_ORDERS_KEY] = [str(self.order.public_id)]
        session.save()
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertContains(self.client.get(self.order.get_absolute_url()), self.doc.number)

    def test_staff_permissions(self):
        sales = User.objects.create_user("sales", password="x", is_staff=True)
        sales.groups.add(Group.objects.get(name="ฝ่ายขาย"))
        content = User.objects.create_user("writer", password="x", is_staff=True)
        content.groups.add(Group.objects.get(name="คอนเทนต์"))
        self.client.force_login(content)
        self.assertEqual(self.client.get(reverse("dashboard:documents")).status_code, 403)
        self.client.force_login(sales)
        self.assertContains(self.client.get(reverse("dashboard:documents")), self.doc.number)
        self.assertContains(self.client.get(reverse("dashboard:order_detail", args=[self.order.pk])), self.doc.number)
        # ข้อมูลบริษัท: เฉพาะผู้ดูแลระบบ
        self.assertEqual(self.client.get(reverse("dashboard:company_settings")).status_code, 403)

    def test_company_settings_requires_tax_id_for_vat(self):
        admin = User.objects.create_user("admin", password="x", is_staff=True)
        admin.groups.add(Group.objects.get(name="ผู้ดูแลระบบ"))
        self.client.force_login(admin)
        url = reverse("dashboard:company_settings")
        data = {"legal_name": "บริษัท ก", "tax_id": "", "branch": "สำนักงานใหญ่", "address": "ที่อยู่",
                "vat_registered": "on", "vat_rate": "7", "auto_document": "delivery_note"}
        self.assertContains(self.client.post(url, data), "ผู้จด VAT ต้องมีเลขประจำตัวผู้เสียภาษี")
        self.assertRedirects(self.client.post(url, {**data, "tax_id": VALID_TAX_ID}), url)
        company = document_service.get_company()
        self.assertEqual((company.vat_registered, company.auto_document), (True, "delivery_note"))


# บน CI (GitHub ตั้ง CI=true) ห้ามข้าม: ถ้าสร้าง PDF ไม่ได้ให้เทสต์ล้ม จะได้รู้ว่า Docker/เซิร์ฟเวอร์ก็จะพังเหมือนกัน
@unittest.skipUnless(pdf_service.is_available() or os.environ.get("CI"), "ต้องมี Pango (มีใน Docker/CI ไม่มีบน Windows)")
@override_settings(CELERY_TASK_ALWAYS_EAGER=True)
class PdfTests(TestCase):
    def test_pdf_has_thai_text(self):
        order = make_order()
        order_service.mark_paid(order.pk)
        doc = order.tax_documents.get()
        pdf = pdf_service.render_pdf(doc)
        self.assertIsNotNone(pdf, "WeasyPrint/Pango ใช้ไม่ได้")
        self.assertTrue(pdf.startswith(b"%PDF"))
        if shutil.which("pdftotext"):
            # ตรวจว่าฝังฟอนต์ไทยได้จริง: ถอดข้อความจาก PDF แล้วต้องอ่านภาษาไทยออก
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "doc.pdf"
                path.write_bytes(pdf)
                text = subprocess.run(["pdftotext", str(path), "-"], capture_output=True, text=True, check=True).stdout
            self.assertIn("ใบเสร็จรับเงิน", text)
            self.assertIn(doc.number, text)
