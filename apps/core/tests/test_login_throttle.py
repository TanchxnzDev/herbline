"""ทดสอบการกันเดารหัสผ่าน: หน้าพนักงาน, หน้าสมาชิก และหน้าขอรีเซ็ตรหัสผ่าน"""
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from apps.core.services import login_throttle
from apps.members.services import member_service

User = get_user_model()
PASSWORD = "Herb-test-pass-9"


@override_settings(
    LOGIN_MAX_FAILURES_PER_ACCOUNT=3, LOGIN_MAX_FAILURES_PER_IP=10,
    LOGIN_FAILURE_WINDOW=900, LOGIN_LOCKOUT_SECONDS=900, CELERY_TASK_ALWAYS_EAGER=True,
)
class LoginThrottleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user("boss", password=PASSWORD, is_staff=True)
        cls.member = member_service.register_member(
            first_name="สมชาย", last_name="ใจดี", email="m@example.com",
            phone="0811111111", password=PASSWORD, sponsor_code="",
        )

    def setUp(self):
        cache.clear()  # ตัวนับอยู่ใน cache ล้างทุกเทสต์ไม่ให้ค้างข้ามกัน

    def staff_login(self, password, username="boss", ip="10.0.0.1"):
        return self.client.post(reverse("core:login"), {"username": username, "password": password},
                                REMOTE_ADDR=ip)

    def test_locks_account_after_failures_even_with_right_password(self):
        for _ in range(2):
            self.assertContains(self.staff_login("wrong"), "ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง")
        self.assertContains(self.staff_login("wrong"), "กรุณาลองใหม่ในอีก 15 นาที")
        # ถูกล็อกแล้ว ใส่รหัสถูกก็ยังเข้าไม่ได้
        resp = self.staff_login(PASSWORD)
        self.assertContains(resp, "กรุณาลองใหม่ในอีก")
        self.assertNotIn("_auth_user_id", self.client.session)
        # ล็อกตามบัญชี: เปลี่ยน IP ก็ยังเข้าไม่ได้ (ชื่อพิมพ์ตัวใหญ่ก็นับเป็นบัญชีเดียวกัน)
        self.assertContains(self.staff_login(PASSWORD, username="BOSS", ip="10.9.9.9"), "กรุณาลองใหม่ในอีก")

    def test_success_resets_account_counter(self):
        self.staff_login("wrong")
        self.staff_login("wrong")
        self.assertRedirects(self.staff_login(PASSWORD), reverse("core:dashboard"), fetch_redirect_response=False)
        self.client.logout()
        # ตัวนับเริ่มใหม่: ผิดอีก 2 ครั้งยังไม่ล็อก
        self.staff_login("wrong")
        self.assertContains(self.staff_login("wrong"), "ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง")

    def test_ip_limit_stops_spraying_many_accounts(self):
        for i in range(10):
            self.staff_login("wrong", username=f"user{i}")
        # IP นี้ถูกล็อก แม้บัญชีที่ลองจะยังไม่เคยผิดเลย
        self.assertContains(self.staff_login(PASSWORD), "กรุณาลองใหม่ในอีก")
        # IP อื่นยังเข้าได้ตามปกติ
        resp = self.staff_login(PASSWORD, ip="10.0.0.2")
        self.assertEqual(resp.status_code, 302)

    def test_member_login_is_throttled(self):
        url = reverse("members:login")
        for _ in range(3):
            resp = self.client.post(url, {"username": self.member.code, "password": "wrong"})
        self.assertContains(resp, "กรุณาลองใหม่ในอีก")
        # ล็อกตามสิ่งที่พิมพ์มา: ใช้เบอร์โทรแทนรหัสสมาชิกก็ยังนับแยก ไม่โดนล็อกด้วย
        resp = self.client.post(url, {"username": "0811111111", "password": PASSWORD}, REMOTE_ADDR="10.1.1.1")
        self.assertEqual(resp.status_code, 302)

    def test_password_reset_limited_without_revealing(self):
        url = reverse("members:password_reset")
        for _ in range(5):
            resp = self.client.post(url, {"email": "m@example.com"})
            self.assertRedirects(resp, reverse("members:password_reset_done"), fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 3)  # ส่งได้ 3 ฉบับต่อชั่วโมง ที่เหลือเงียบ


class ClientIpTests(TestCase):
    def test_ignores_forwarded_header_without_proxy(self):
        req = RequestFactory().get("/", REMOTE_ADDR="1.1.1.1", HTTP_X_FORWARDED_FOR="9.9.9.9")
        self.assertEqual(login_throttle.client_ip(req), "1.1.1.1")

    @override_settings(TRUSTED_PROXY_COUNT=1)
    def test_takes_rightmost_hop_behind_proxy(self):
        # ผู้โจมตีใส่ 9.9.9.9 มาเอง Nginx ต่อท้ายด้วย IP จริง 2.2.2.2
        req = RequestFactory().get("/", REMOTE_ADDR="127.0.0.1", HTTP_X_FORWARDED_FOR="9.9.9.9, 2.2.2.2")
        self.assertEqual(login_throttle.client_ip(req), "2.2.2.2")
