"""ยืนยันตัวตน 2 ขั้นของพนักงาน"""
import time
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.core.models import StaffOTP
from apps.core.services import otp_service

User = get_user_model()


@override_settings(STAFF_2FA_REQUIRED=True)
class StaffOTPTests(TestCase):
    def setUp(self):
        cache.clear()
        self.staff = User.objects.create_user("staff", password="x", is_staff=True)
        self.staff.groups.add(Group.objects.get(name="ผู้ดูแลระบบ"))
        self.client.force_login(self.staff)
        self.dash = reverse("core:dashboard")

    def setup_device(self):
        self.client.get(reverse("core:otp_setup"))
        device = StaffOTP.objects.get(user=self.staff)
        self.client.post(reverse("core:otp_setup"), {"code": otp_service.current_code(device.secret)})
        device.refresh_from_db()
        return device

    def test_rfc6238_reference_vector(self):
        # RFC 6238 ภาคผนวก B: secret "12345678901234567890" เวลา 59 วินาที -> 94287082 (6 หลักท้าย 287082)
        self.assertEqual(otp_service.current_code("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ", at=59), "287082")

    def test_staff_pages_require_setup_then_code(self):
        resp = self.client.get(self.dash)
        self.assertTrue(resp["Location"].startswith(reverse("core:otp_verify")))
        self.assertRedirects(self.client.get(resp["Location"]), f"{reverse('core:otp_setup')}?next={self.dash}",
                             fetch_redirect_response=False)
        page = self.client.get(reverse("core:otp_setup"))
        self.assertContains(page, "<svg")
        device = self.setup_device()
        self.assertIsNotNone(device.confirmed_at)
        self.assertEqual(len(device.backup_codes), 8)
        self.assertEqual(self.client.get(self.dash).status_code, 200)

        # ล็อกอินใหม่ ต้องใส่รหัสอีกครั้ง
        self.client.logout()
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.dash).status_code, 302)
        with mock.patch("time.time", return_value=time.time() + 60):
            resp = self.client.post(reverse("core:otp_verify"), {"code": otp_service.current_code(device.secret),
                                                                  "next": self.dash})
        self.assertRedirects(resp, self.dash)

    def test_backup_code_works_once(self):
        self.client.get(reverse("core:otp_setup"))
        device = StaffOTP.objects.get(user=self.staff)
        self.client.post(reverse("core:otp_setup"), {"code": otp_service.current_code(device.secret)})
        codes = self.client.get(reverse("core:otp_setup")).context["codes"]
        self.client.logout()
        self.client.force_login(self.staff)
        self.client.post(reverse("core:otp_verify"), {"code": codes[0].upper()})
        self.assertEqual(self.client.get(self.dash).status_code, 200)
        self.client.logout()
        self.client.force_login(self.staff)
        self.assertContains(self.client.post(reverse("core:otp_verify"), {"code": codes[0]}), "รหัสไม่ถูกต้อง")

    def test_same_code_cannot_be_reused_and_wrong_codes_lock(self):
        device = self.setup_device()
        used = otp_service.current_code(device.secret)
        self.client.logout()
        self.client.force_login(self.staff)
        self.assertContains(self.client.post(reverse("core:otp_verify"), {"code": used}), "รหัสไม่ถูกต้อง")
        for _ in range(4):
            self.client.post(reverse("core:otp_verify"), {"code": "000000"})
        self.assertContains(self.client.post(reverse("core:otp_verify"), {"code": "000000"}), "กรุณาลองใหม่ในอีก")

    def test_admin_can_reset_and_members_unaffected(self):
        self.setup_device()
        other = User.objects.create_user("wh", password="x", is_staff=True)
        StaffOTP.objects.create(user=other, secret="GEZDGNBVGY3TQOJQ", confirmed_at="2026-01-01T00:00:00Z")
        self.client.post(reverse("dashboard:user_otp_reset", args=[other.pk]))
        self.assertFalse(StaffOTP.objects.filter(user=other).exists())

        member = User.objects.create_user("m", password="x")
        self.client.force_login(member)
        # สมาชิก (ไม่ใช่พนักงาน) ไม่ถูกพาไปหน้ารหัส 2 ขั้น
        self.assertNotIn("/staff/2fa/", self.client.get(reverse("members:dashboard")).get("Location", ""))
        self.assertEqual(self.client.get(reverse("core:otp_verify")).status_code, 403)

    def test_htmx_request_gets_client_redirect(self):
        resp = self.client.get(reverse("dashboard:orders"), headers={"HX-Request": "true"})
        self.assertTrue(resp["HX-Redirect"].startswith(reverse("core:otp_verify")))
