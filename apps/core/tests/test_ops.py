"""ทดสอบส่วนที่ใช้ตอนขึ้นเซิร์ฟเวอร์: /healthz และอีเมลแจ้ง error"""
import logging
import os
import subprocess
import sys
from unittest import mock

from django.conf import settings
from django.core import mail
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings

from apps.core.log_handlers import ThrottledAdminEmailHandler


class HealthzTests(TestCase):
    def test_ok(self):
        resp = self.client.get("/healthz")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"status": "ok", "database": True, "cache": True})
        self.assertIn("no-store", resp["Cache-Control"])

    def test_cache_down_returns_503_without_details(self):
        with mock.patch("apps.core.health.cache.set", side_effect=ConnectionError("redis://secret-host")), \
                self.assertLogs("apps.core.health", "ERROR"):
            resp = self.client.get("/healthz")
        self.assertEqual(resp.status_code, 503)
        self.assertEqual(resp.json()["cache"], False)
        self.assertNotContains(resp, "secret-host", status_code=503)


@override_settings(ADMINS=["admin@example.com"], DEBUG=False)
class AdminEmailTests(TestCase):
    def setUp(self):
        cache.clear()
        self.handler = ThrottledAdminEmailHandler()

    def record(self, msg="boom", line=10):
        try:
            raise ValueError(msg)
        except ValueError:
            exc = sys.exc_info()
        return logging.LogRecord("django.request", logging.ERROR, "/app/x.py", line, msg, None, exc)

    def test_same_error_mailed_once(self):
        for _ in range(5):
            self.handler.emit(self.record())
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["admin@example.com"])

    def test_different_errors_each_mailed(self):
        self.handler.emit(self.record("a", 10))
        self.handler.emit(self.record("b", 20))
        self.assertEqual(len(mail.outbox), 2)

    def test_cache_down_still_mails(self):
        with mock.patch("apps.core.log_handlers.cache.add", side_effect=ConnectionError):
            self.handler.emit(self.record())
        self.assertEqual(len(mail.outbox), 1)


class TestSiteModeTests(TestCase):
    def test_header_and_banner_only_on_test_site(self):
        self.assertNotIn("X-Robots-Tag", self.client.get("/"))
        with override_settings(SITE_IS_TEST=True):
            client = self.client_class()
            resp = client.get("/")
            self.assertEqual(resp["X-Robots-Tag"], "noindex, nofollow")
            self.assertContains(resp, "เว็บทดสอบ กรุณาใช้ข้อมูลสมมติ")


class ProductionGuardTests(SimpleTestCase):
    def load(self, **env):
        base = {**os.environ, "DJANGO_SETTINGS_MODULE": "config.settings.production", "PAYMENT_GATEWAY": "omise",
                "SECRET_KEY": "x" * 50, "DATABASE_URL": "postgres://herbline:strong-pass@db/herbline", "DEBUG": "False",
                "PYTHONIOENCODING": "utf-8"}
        return subprocess.run([sys.executable, "-c", "import config.settings.production"], env={**base, **env},
                              cwd=settings.BASE_DIR, capture_output=True, text=True, encoding="utf-8")

    def test_example_values_refused(self):
        self.assertEqual(self.load().returncode, 0, self.load().stderr)
        self.assertIn("SECRET_KEY", self.load(SECRET_KEY="change-me").stderr)
        self.assertIn("POSTGRES_PASSWORD", self.load(DATABASE_URL="postgres://herbline:herbline@db/herbline").stderr)
