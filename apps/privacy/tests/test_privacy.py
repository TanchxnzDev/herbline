"""ทดสอบ PDPA: การยินยอม, ดาวน์โหลดข้อมูล, คำขอ, ปิดบังข้อมูล"""
import json
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.billing.models import TaxDocument
from apps.members.services import member_service
from apps.orders.models import Order
from apps.orders.services import order_service
from apps.privacy.models import ConsentRecord, DataRequest
from apps.privacy.services import privacy_service

User = get_user_model()
PASSWORD = "Herb-test-pass-9"


def make_member(phone="0811111111", sponsor_code=""):
    return member_service.register_member(
        first_name="สมชาย", last_name="ใจดี", email=f"{phone}@example.com", phone=phone,
        password=PASSWORD, sponsor_code=sponsor_code,
    )


def make_paid_order(user):
    order = Order.objects.create(
        number=f"HB{user.pk:07d}", user=user, payment_method="promptpay", subtotal=Decimal("590"), total=Decimal("590"),
        full_name="สมชาย ใจดี", phone="0811111111", email="a@example.com", address_line="99/1 ถนนลับ",
        subdistrict="คลองเกลือ", district="ปากเกร็ด", province="นนทบุรี", postcode="11120",
    )
    order_service.mark_paid(order.pk)
    return order


@override_settings(PRIVACY_POLICY_VERSION="2026-11-28", CELERY_TASK_ALWAYS_EAGER=True)
class ConsentTests(TestCase):
    def test_register_records_consent_with_version(self):
        resp = self.client.post(reverse("members:register"), {
            "first_name": "สมหญิง", "last_name": "ดีใจ", "phone": "0822222222", "email": "",
            "password": PASSWORD, "sponsor_code": "", "accept": "on",
        }, REMOTE_ADDR="10.1.2.3")
        self.assertEqual(resp.status_code, 302)
        consent = ConsentRecord.objects.get()
        self.assertEqual((consent.policy_version, consent.method, consent.ip_address),
                         ("2026-11-28", "register", "10.1.2.3"))

    def test_register_requires_accept_and_links_policy(self):
        resp = self.client.post(reverse("members:register"), {
            "first_name": "ก", "last_name": "ข", "phone": "0833333333", "password": PASSWORD,
        })
        self.assertContains(resp, "กรุณายอมรับเงื่อนไข")
        self.assertContains(resp, reverse("content:page", args=["privacy"]))
        self.assertFalse(ConsentRecord.objects.exists())

    def test_policy_page_and_footer_link(self):
        self.assertContains(self.client.get("/privacy/"), "พระราชบัญญัติคุ้มครองข้อมูลส่วนบุคคล")
        self.assertContains(self.client.get("/"), 'href="/privacy/"')
        self.assertContains(self.client.get("/"), 'id="cookie-notice"')


@override_settings(CELERY_TASK_ALWAYS_EAGER=True)
class MemberSelfServiceTests(TestCase):
    def setUp(self):
        self.member = make_member()
        self.order = make_paid_order(self.member.user)
        self.client.force_login(self.member.user)

    def test_download_my_data(self):
        resp = self.client.get(reverse("members:privacy_export"))
        self.assertIn("attachment", resp["Content-Disposition"])
        data = json.loads(resp.content)
        self.assertEqual(data["member"]["code"], self.member.code)
        self.assertEqual(data["orders"][0]["number"], self.order.number)
        self.assertEqual(data["orders"][0]["ship_to"]["phone"], "0811111111")

    def test_submit_request_once(self):
        url = reverse("members:privacy")
        self.client.post(url, {"kind": "delete", "details": "ไม่ใช้แล้ว"})
        req = DataRequest.objects.get()
        self.assertEqual((req.member_code, req.kind, req.status), (self.member.code, "delete", "new"))
        self.assertEqual(round((req.due_at - req.created_at).total_seconds() / 86400), 30)
        # ส่งซ้ำระหว่างรอ ไม่สร้างใหม่
        resp = self.client.post(url, {"kind": "delete"}, follow=True)
        self.assertContains(resp, "มีคำขอประเภทนี้ที่รอดำเนินการอยู่แล้ว")
        self.assertEqual(DataRequest.objects.count(), 1)


@override_settings(CELERY_TASK_ALWAYS_EAGER=True)
class AnonymizeTests(TestCase):
    def setUp(self):
        self.sponsor = make_member("0800000000")
        self.member = make_member("0811111111", sponsor_code=self.sponsor.code)
        self.child = make_member("0822222222", sponsor_code=self.member.code)
        self.order = make_paid_order(self.member.user)
        self.receipt = TaxDocument.objects.get(order=self.order)
        self.req = privacy_service.submit_request(self.member.user, kind="delete")
        self.admin = User.objects.create_user("admin", password="x", is_staff=True)
        self.admin.groups.add(Group.objects.get(name="ผู้ดูแลระบบ"))
        # สมาชิกล็อกอินค้างไว้ในอีก client
        self.member_client = self.client_class()
        self.member_client.force_login(self.member.user)

    def test_staff_anonymizes(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("dashboard:privacy_anonymize", args=[self.req.pk]), {"note": "ตามคำขอ"})

        user = User.objects.get(pk=self.member.user_id)
        self.assertFalse(user.is_active)
        self.assertFalse(user.has_usable_password())
        self.assertNotIn("สมชาย", user.first_name)
        self.assertEqual(user.email, "")
        self.member.refresh_from_db()
        self.assertEqual(self.member.phone, "")
        # สายงานยังอยู่ครบ
        self.assertEqual(self.member.sponsor_id, self.sponsor.pk)
        self.child.refresh_from_db()
        self.assertEqual(self.child.sponsor_id, self.member.pk)
        # คำสั่งซื้อ: ไม่มีข้อมูลระบุตัว แต่ยอดเงินและจังหวัดยังอยู่
        self.order.refresh_from_db()
        self.assertEqual((self.order.phone, self.order.email, self.order.address_line), ("", "", ""))
        self.assertEqual((self.order.total, self.order.province), (Decimal("590.00"), "นนทบุรี"))
        # ใบเสร็จเป็นเอกสารภาษี ไม่แก้
        self.receipt.refresh_from_db()
        self.assertEqual(self.receipt.buyer["name"], "สมชาย ใจดี")
        # คำขอปิดแล้ว + session เดิมของสมาชิกใช้ไม่ได้
        self.req.refresh_from_db()
        self.assertEqual((self.req.status, self.req.handled_by), ("done", self.admin))
        self.assertEqual(self.member_client.get(reverse("members:dashboard")).status_code, 302)
        # ล็อกอินด้วยเบอร์เดิมไม่ได้
        self.assertFalse(self.client_class().login(username="0811111111", password=PASSWORD))

    def test_only_admin_role(self):
        sales = User.objects.create_user("sales", password="x", is_staff=True)
        sales.groups.add(Group.objects.get(name="ฝ่ายขาย"))
        self.client.force_login(sales)
        self.assertEqual(self.client.get(reverse("dashboard:privacy")).status_code, 403)
        self.assertEqual(self.client.post(reverse("dashboard:privacy_anonymize", args=[self.req.pk])).status_code, 403)
        self.assertTrue(User.objects.get(pk=self.member.user_id).is_active)

    def test_staff_account_cannot_be_anonymized_here(self):
        with self.assertRaises(privacy_service.PrivacyError):
            privacy_service.anonymize_user(self.admin.pk, by=self.admin)

    def test_list_and_export(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("dashboard:privacy")), self.member.code)
        resp = self.client.get(reverse("dashboard:privacy_export", args=[self.req.pk]))
        self.assertEqual(json.loads(resp.content)["member"]["code"], self.member.code)
