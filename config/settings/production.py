"""Settings สำหรับ production: DEBUG ปิดเสมอ, static เสิร์ฟผ่าน WhiteNoise (หรือ Nginx)"""
from .base import *  # noqa: F401,F403
from .base import DATABASES, SECRET_KEY, SITE_IS_TEST, env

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
SECURE_HSTS_SECONDS = 0 if SITE_IS_TEST else env.int("SECURE_HSTS_SECONDS", default=60 * 60 * 24 * 30)
# มีผลกับ subdomain ทั้งหมดของโดเมน เปิดเองเมื่อแน่ใจว่าทุก subdomain ใช้ https แล้ว
SECURE_HSTS_INCLUDE_SUBDOMAINS = env.bool("SECURE_HSTS_INCLUDE_SUBDOMAINS", default=False)
SECURE_HSTS_PRELOAD = False
# ตั้งใจปิดสองข้อบน จึงไม่ต้องเตือนใน check --deploy
SILENCED_SYSTEM_CHECKS = ["security.W005", "security.W021"] + (["security.W004"] if SITE_IS_TEST else [])
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
X_FRAME_OPTIONS = "DENY"
# Docker เช็ก /healthz ทาง http ภายในเครื่อง ไม่ผ่าน Nginx จึงไม่ต้อง redirect ไป https
SECURE_REDIRECT_EXEMPT = [r"^healthz$"]

# ---------------------------------------------------------------------------
# Logging: ทุกอย่างออก stdout (Docker เก็บเป็นไฟล์และหมุนเวียนให้ ดู docker-compose.prod.yml)
# error 500 และงาน Celery ที่ล้ม ส่งอีเมลหา ADMINS (ส่งผ่าน SMTP ของเราเอง ไม่ใช้บริการเฝ้า error ภายนอก)
# ---------------------------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"require_debug_false": {"()": "django.utils.log.RequireDebugFalse"}},
    "formatters": {"simple": {"format": "{levelname} {asctime} {name} {message}", "style": "{"}},
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "simple"},
        "mail_admins": {
            "level": "ERROR",
            "filters": ["require_debug_false"],
            "class": "apps.core.log_handlers.ThrottledAdminEmailHandler",
        },
        "null": {"class": "logging.NullHandler"},
    },
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", default="INFO")},
    "loggers": {
        "django.request": {"handlers": ["console", "mail_admins"], "level": "ERROR", "propagate": False},
        "celery.app.trace": {"handlers": ["console", "mail_admins"], "level": "INFO", "propagate": False},
        # เรื่องที่ต้องมีคนจัดการ เช่น เงินเข้าหลังยกเลิกคำสั่งซื้อ
        "herbline.alerts": {"handlers": ["console", "mail_admins"], "level": "INFO", "propagate": False},
        # บอตยิงด้วยโดเมนแปลก ๆ ทุกวัน ไม่ต้องแจ้ง
        "django.security.DisallowedHost": {"handlers": ["null"], "propagate": False},
    },
}

# กันลืมเปิดโหมดจำลองการชำระเงินบนเว็บจริง
from django.core.exceptions import ImproperlyConfigured  # noqa: E402

from .base import PAYMENT_GATEWAY  # noqa: E402

if PAYMENT_GATEWAY == "mock":
    raise ImproperlyConfigured("production ห้ามใช้ PAYMENT_GATEWAY=mock")

# กันลืมเปลี่ยนค่าตัวอย่างใน .env.example (ใครก็รู้ค่านี้ ปลอมลิงก์รีเซ็ตรหัสผ่านได้)
if SECRET_KEY == "change-me" or len(SECRET_KEY) < 32:
    raise ImproperlyConfigured("SECRET_KEY ยังเป็นค่าตัวอย่างหรือสั้นกว่า 32 ตัวอักษร ให้สุ่มใหม่ใน .env")
if DATABASES["default"].get("PASSWORD") in ("herbline", "change-me"):
    raise ImproperlyConfigured("รหัสฐานข้อมูลยังเป็นค่าตัวอย่าง แก้ POSTGRES_PASSWORD และ DATABASE_URL ใน .env ให้ตรงกัน")
