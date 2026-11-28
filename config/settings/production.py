"""Settings สำหรับ production: DEBUG ปิดเสมอ, static เสิร์ฟผ่าน WhiteNoise (หรือ Nginx)"""
from .base import *  # noqa: F401,F403
from .base import env

DEBUG = False

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    # บีบอัด + ใส่ hash ในชื่อไฟล์ ให้ browser cache ได้นาน
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# ---------------------------------------------------------------------------
# Security
# ---------------------------------------------------------------------------
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=60 * 60 * 24 * 30)
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
X_FRAME_OPTIONS = "DENY"

# กันลืมเปิดโหมดจำลองการชำระเงินบนเว็บจริง
from django.core.exceptions import ImproperlyConfigured  # noqa: E402

from .base import PAYMENT_GATEWAY  # noqa: E402

if PAYMENT_GATEWAY == "mock":
    raise ImproperlyConfigured("production ห้ามใช้ PAYMENT_GATEWAY=mock")
