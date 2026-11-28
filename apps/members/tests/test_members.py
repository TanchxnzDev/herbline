from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.catalog.models import Category, Product
from apps.members.models import Member
from apps.members.selectors import member_selector
from apps.members.services import member_service
from apps.members.services.member_service import LineProfile
from apps.orders.models import Order
from apps.orders.services import cart_service

User = get_user_model()
PASSWORD = "Herb-test-pass-9"


def make_member(phone="0811111111", sponsor_code="", **kw):
    return member_service.register_member(
        first_name=kw.get("first_name", "สมชาย"), last_name="ใจดี", email=kw.get("email", ""),
        phone=phone, password=PASSWORD, sponsor_code=sponsor_code,
    )


class RegistrationTests(TestCase):
    def test_code_and_tree_path(self):
        a = make_member("0811111111")
        b = make_member("0822222222", sponsor_code=a.code)
        c = make_member("0833333333", sponsor_code=b.code)
        self.assertEqual(a.code, str(100000 + a.pk))
        self.assertEqual(a.user.username, a.code)
        self.assertEqual(c.path, f"/{a.pk}/{b.pk}/{c.pk}/")
        self.assertEqual(c.depth, 2)
        # ทีมทั้งหมดใต้ a หาได้ด้วย query เดียว
        self.assertEqual(Member.objects.filter(path__startswith=a.path).exclude(pk=a.pk).count(), 2)

    def test_duplicate_phone_and_bad_sponsor(self):
        make_member("0811111111")
        with self.assertRaises(member_service.RegistrationError):
            make_member("081-111-1111")
        with self.assertRaises(member_service.RegistrationError):
            make_member("0899999999", sponsor_code="nope")

    def test_register_view_uses_ref_link(self):
        sponsor = make_member("0811111111")
        self.client.get(f"/?ref={sponsor.code}")
        resp = self.client.get(reverse("members:register"))
        self.assertContains(resp, f'value="{sponsor.code}"')
        resp = self.client.post(reverse("members:register"), {
            "first_name": "ใหม่", "last_name": "สมาชิก", "phone": "0844444444", "email": "new@example.com",
            "password": PASSWORD, "sponsor_code": sponsor.code, "accept": "on",
        })
        self.assertRedirects(resp, reverse("members:dashboard"))
        new = Member.objects.get(phone="0844444444")
        self.assertEqual(new.sponsor, sponsor)


class LoginTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = make_member("0811111111", email="a@example.com")

    def test_login_by_code_phone_email(self):
        for ident in (self.member.code, "081-111-1111", "A@example.com"):
            self.client.logout()
            resp = self.client.post(reverse("members:login"), {"username": ident, "password": PASSWORD})
            self.assertRedirects(resp, reverse("members:dashboard"), fetch_redirect_response=False, msg_prefix=ident)

    def test_wrong_password(self):
        resp = self.client.post(reverse("members:login"), {"username": self.member.code, "password": "x"})
        self.assertContains(resp, "ข้อมูลเข้าสู่ระบบไม่ถูกต้อง")

    def test_member_pages_require_login(self):
        for name in ("members:dashboard", "members:orders", "members:team", "members:profile"):
            resp = self.client.get(reverse(name))
            self.assertTrue(resp["Location"].startswith(reverse("members:login")), name)

    def test_member_pages_render(self):
        self.client.force_login(self.member.user)
        for name in ("members:dashboard", "members:orders", "members:team", "members:profile"):
            self.assertContains(self.client.get(reverse(name)), self.member.code, msg_prefix=name)

    @override_settings(CELERY_TASK_ALWAYS_EAGER=True)
    def test_password_reset_email_via_celery(self):
        self.client.post(reverse("members:password_reset"), {"email": "a@example.com"})
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("/account/password-reset/", mail.outbox[0].body)


class LineLoginTests(TestCase):
    def test_creates_then_reuses_member(self):
        profile = LineProfile(user_id="U123", display_name="คุณเอ")
        m1, created = member_service.get_or_create_line_member(profile)
        m2, created2 = member_service.get_or_create_line_member(profile)
        self.assertTrue(created)
        self.assertFalse(created2)
        self.assertEqual(m1.pk, m2.pk)
        self.assertFalse(m1.user.has_usable_password())

    @override_settings(LINE_CHANNEL_ID="123", LINE_CHANNEL_SECRET="s", SITE_URL="http://testserver")
    def test_callback_flow(self):
        resp = self.client.get(reverse("members:line_login"))
        self.assertTrue(resp["Location"].startswith("https://access.line.me/"))
        state = self.client.session["line_oauth"]["state"]

        async def fake_profile(code, nonce):
            return LineProfile(user_id="U999", display_name="คุณบี")

        with mock.patch("apps.members.services.line_service.fetch_profile", side_effect=fake_profile):
            resp = self.client.get(reverse("members:line_callback"), {"state": state, "code": "abc"})
        self.assertRedirects(resp, reverse("members:profile"), fetch_redirect_response=False)
        self.assertTrue(Member.objects.filter(line_user_id="U999").exists())

    def test_callback_rejects_bad_state(self):
        resp = self.client.get(reverse("members:line_callback"), {"state": "forged", "code": "abc"})
        self.assertEqual(resp.status_code, 400)


class MemberPricingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cat = Category.objects.create(name="c", slug="c")
        cls.product = Product.objects.create(
            category=cat, name="x", slug="x", price=Decimal("590"), member_price=Decimal("500"), pv=Decimal("40"),
        )
        cls.sponsor = make_member("0811111111")
        cls.member = make_member("0822222222", sponsor_code=cls.sponsor.code)

    def test_member_gets_member_price_and_sponsor_as_referrer(self):
        self.client.force_login(self.member.user)
        self.client.post(reverse("orders:cart_add"), {"product_id": self.product.pk, "quantity": 2})
        resp = self.client.get(reverse("orders:cart"))
        self.assertContains(resp, "฿1,000.00")
        with override_settings(PAYMENT_GATEWAY="mock", CELERY_TASK_ALWAYS_EAGER=True):
            self.client.post(reverse("orders:checkout"), {
                "full_name": "ก", "phone": "0822222222", "email": "m@example.com", "address_line": "1",
                "province": "นนทบุรี", "district": "ปากเกร็ด", "subdistrict": "คลองเกลือ", "postcode": "11120",
                "payment_method": "promptpay",
            })
        order = Order.objects.get()
        self.assertEqual(order.subtotal, Decimal("1000"))
        self.assertEqual(order.referrer_code, self.sponsor.code)
        self.assertEqual(order.user, self.member.user)

    def test_guest_pays_normal_price(self):
        self.client.post(reverse("orders:cart_add"), {"product_id": self.product.pk})
        self.assertContains(self.client.get(reverse("orders:cart")), "฿590.00")

    def test_dashboard_month_pv(self):
        Order.objects.create(
            user=self.member.user, number="HBX", payment_method="promptpay", status=Order.Status.PAID,
            paid_at=timezone.now(), total=Decimal("1000"), total_pv=Decimal("120"),
            full_name="ก", phone="0", email="e@e.com", address_line="1", subdistrict="a", district="b",
            province="c", postcode="10000",
        )
        stats = member_selector.dashboard_stats(self.member)
        self.assertEqual(stats.month_pv, Decimal("120"))
        self.assertEqual(stats.pv_remaining, Decimal("280"))
        sponsor_stats = member_selector.dashboard_stats(self.sponsor)
        self.assertEqual((sponsor_stats.direct_count, sponsor_stats.team_count), (1, 1))
