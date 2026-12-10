"""
Settings ที่ใช้ร่วมกันทุก environment

ค่าลับทั้งหมดอ่านจาก .env ผ่าน django-environ (ห้าม hardcode)
local.py / production.py จะ import จากไฟล์นี้แล้ว override เฉพาะส่วนที่ต่างกัน
"""
from pathlib import Path

import environ
from celery.schedules import crontab

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env(
    DEBUG=(bool, False),
    ALLOWED_HOSTS=(list, []),
    CSRF_TRUSTED_ORIGINS=(list, []),
    CELERY_TASK_ALWAYS_EAGER=(bool, False),
)
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("SECRET_KEY")
DEBUG = env("DEBUG")
# เว็บทดสอบ: ห้าม search engine เก็บ, มีแถบแจ้ง, ปิด HSTS
SITE_IS_TEST = env.bool("SITE_IS_TEST", default=False)
# พนักงานต้องใช้รหัสจากแอป Authenticator ทุกครั้งที่ล็อกอิน (local.py ปิดไว้ให้ลองในเครื่องสะดวก)
STAFF_2FA_REQUIRED = env.bool("STAFF_2FA_REQUIRED", default=True)
ALLOWED_HOSTS = env("ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = env("CSRF_TRUSTED_ORIGINS")

# ---------------------------------------------------------------------------
# Applications
# ---------------------------------------------------------------------------
DJANGO_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "django.contrib.sitemaps",
]
THIRD_PARTY_APPS = [
    "django_htmx",
]
LOCAL_APPS = [
    "apps.core",
    "apps.catalog",
    "apps.content",
    "apps.orders",
    "apps.billing",
    "apps.privacy",
    "apps.members",
    "apps.dashboard",
    "apps.ai_analyst",
    "apps.notifications",
]
INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

MIDDLEWARE = [
    "apps.core.middleware.NoIndexTestSiteMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
    "apps.members.middleware.ReferralMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.core.context_processors.site",
                "apps.orders.context_processors.cart",
                "apps.catalog.context_processors.nav",
            ],
        },
    },
]

# ---------------------------------------------------------------------------
# Database: ใช้ DATABASE_URL เช่น postgres://user:pass@host:5432/herbline
# ---------------------------------------------------------------------------
DATABASES = {"default": env.db("DATABASE_URL")}
DATABASES["default"]["CONN_MAX_AGE"] = env.int("DB_CONN_MAX_AGE", default=60)
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True

# การเชื่อมต่อแบบอ่านอย่างเดียว สำหรับ AI วิเคราะห์ข้อมูล
# production: ตั้ง DATABASE_READONLY_URL เป็น user ที่ได้สิทธิ์ SELECT เฉพาะ view rpt_* เท่านั้น
if env("DATABASE_READONLY_URL", default=""):
    DATABASES["readonly"] = env.db("DATABASE_READONLY_URL")
else:
    DATABASES["readonly"] = dict(DATABASES["default"])
    if DATABASES["readonly"]["ENGINE"].endswith("sqlite3"):
        # SQLite: เปิดไฟล์เดียวกันในโหมด read-only
        _db_path = Path(DATABASES["default"]["NAME"])
        _db_path = _db_path if _db_path.is_absolute() else BASE_DIR / _db_path
        DATABASES["readonly"]["NAME"] = f"file:{_db_path.as_posix()}?mode=ro"
        DATABASES["readonly"]["OPTIONS"] = {"uri": True}
# ตอนรัน test ให้ใช้ฐานข้อมูลเดียวกับ default
DATABASES["readonly"]["TEST"] = {"MIRROR": "default"}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------------------
# Cache (Redis ถ้ามี REDIS_URL, ไม่งั้นใช้ memory สำหรับ dev)
# ---------------------------------------------------------------------------
REDIS_URL = env("REDIS_URL", default="")
if REDIS_URL:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": REDIS_URL,
        }
    }
else:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LOGIN_URL = "core:login"
AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",      # พนักงาน: username
    "apps.members.backends.MemberLoginBackend",       # สมาชิก: รหัสสมาชิก / เบอร์โทร / อีเมล
]
# จำผู้ใช้ไว้ 30 วัน (จำรหัสผู้แนะนำจากลิงก์ Affiliate ไว้นานเท่ากัน)
SESSION_COOKIE_AGE = 60 * 60 * 24 * 30

# กันเดารหัสผ่าน (apps/core/services/login_throttle.py)
# ผิดครบจำนวนภายใน LOGIN_FAILURE_WINDOW วินาที -> ล็อก LOGIN_LOCKOUT_SECONDS วินาที
LOGIN_MAX_FAILURES_PER_ACCOUNT = env.int("LOGIN_MAX_FAILURES_PER_ACCOUNT", default=5)
LOGIN_MAX_FAILURES_PER_IP = env.int("LOGIN_MAX_FAILURES_PER_IP", default=20)
LOGIN_FAILURE_WINDOW = env.int("LOGIN_FAILURE_WINDOW", default=15 * 60)
LOGIN_LOCKOUT_SECONDS = env.int("LOGIN_LOCKOUT_SECONDS", default=15 * 60)
# จำนวน reverse proxy หน้า Django (Nginx = 1) ใช้อ่าน IP จริงจาก X-Forwarded-For, dev = 0
TRUSTED_PROXY_COUNT = env.int("TRUSTED_PROXY_COUNT", default=0)
PASSWORD_RESET_TIMEOUT = 60 * 60 * 2

# ---------------------------------------------------------------------------
# i18n
# ---------------------------------------------------------------------------
LANGUAGE_CODE = "th"
TIME_ZONE = "Asia/Bangkok"
USE_I18N = True
USE_TZ = True

# ---------------------------------------------------------------------------
# Static / Media (ทุกอย่างโฮสต์เอง ไม่ใช้ CDN)
# ---------------------------------------------------------------------------
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

# ไฟล์ SCSS ต้นทาง -> CSS ปลายทาง (คอมไพล์ด้วย `python manage.py build_css`)
SCSS_SOURCE = BASE_DIR / "static" / "scss" / "herbline.scss"
SCSS_OUTPUT = BASE_DIR / "static" / "css" / "herbline.css"

# ---------------------------------------------------------------------------
# Celery
# ---------------------------------------------------------------------------
CELERY_BROKER_URL = env("CELERY_BROKER_URL", default=REDIS_URL or "memory://")
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", default=None)
CELERY_TASK_ALWAYS_EAGER = env("CELERY_TASK_ALWAYS_EAGER")
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_TIME_LIMIT = 300
CELERY_TASK_SOFT_TIME_LIMIT = 240
# งานตามเวลา (service beat) expires: ถ้า worker ดับนาน ไม่ให้งานเก่ากองรันซ้ำ
CELERY_BEAT_SCHEDULE = {
    "recheck-payments": {
        "task": "apps.orders.tasks.recheck_payments_task",
        "schedule": crontab(minute="*/10"), "options": {"expires": 540},
    },
    "cancel-unpaid-orders": {
        "task": "apps.orders.tasks.cancel_unpaid_orders_task",
        "schedule": crontab(minute="5,35"), "options": {"expires": 1500},
    },
    "line-daily-summary": {
        "task": "apps.notifications.tasks.daily_summary_task",
        "schedule": crontab(hour=21, minute=0), "options": {"expires": 3600},
    },
    "clear-sessions": {
        "task": "apps.core.tasks.clear_sessions_task",
        "schedule": crontab(hour=4, minute=0), "options": {"expires": 3600},
    },
}

# ---------------------------------------------------------------------------
# Email
# ---------------------------------------------------------------------------
EMAIL_CONFIG = env.email("EMAIL_URL", default="consolemail://")
vars().update(EMAIL_CONFIG)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="Herbline <no-reply@herblinebloom.com>")
# อีเมลรับแจ้งสินค้าใกล้หมด (คั่นด้วย ,) เว้นว่าง = ส่งหาพนักงานบทบาทผู้ดูแลระบบ/คลังสินค้า
STOCK_ALERT_EMAILS = env.list("STOCK_ALERT_EMAILS", default=[])
# อีเมลรับแจ้ง error 500 (คั่นด้วย ,) ใช้ใน production
ADMINS = env.list("ADMINS", default=[])
SERVER_EMAIL = env("SERVER_EMAIL", default=DEFAULT_FROM_EMAIL)

# ---------------------------------------------------------------------------
# Integrations (ค่าจริงอยู่ใน .env)
# ---------------------------------------------------------------------------
ANTHROPIC_API_KEY = env("ANTHROPIC_API_KEY", default="")
OMISE_PUBLIC_KEY = env("OMISE_PUBLIC_KEY", default="")
OMISE_SECRET_KEY = env("OMISE_SECRET_KEY", default="")
LINE_CHANNEL_ID = env("LINE_CHANNEL_ID", default="")
LINE_CHANNEL_SECRET = env("LINE_CHANNEL_SECRET", default="")
# บอทแจ้งเตือนเข้ากลุ่ม (Messaging API channel ของ OA แจ้งเตือน คนละชุดกับ LINE Login ด้านบน)
LINE_BOT_ENABLED = env.bool("LINE_BOT_ENABLED", default=False)
LINE_BOT_CHANNEL_SECRET = env("LINE_BOT_CHANNEL_SECRET", default="")
LINE_BOT_CHANNEL_ACCESS_TOKEN = env("LINE_BOT_CHANNEL_ACCESS_TOKEN", default="")

# ข้อมูลร้านที่แสดงทุกหน้า
SITE_NAME = "Herbline Bloom"

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"simple": {"format": "{levelname} {asctime} {name} {message}", "style": "{"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "simple"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}

# โดเมนที่อนุญาตให้ดาวน์โหลดไฟล์ตอนย้ายข้อมูลจากเว็บเดิม (เพิ่มได้ใน .env คั่นด้วย ,)
LEGACY_IMPORT_HOSTS = env.list("LEGACY_IMPORT_HOSTS", default=["www.herblinebloom.com", "herblinebloom.com"])

# ---------------------------------------------------------------------------
# ร้านค้า / ชำระเงิน
# ---------------------------------------------------------------------------
SITE_URL = env("SITE_URL", default="http://127.0.0.1:8000")
# mock = จำลอง (dev), omise = ของจริง
PAYMENT_GATEWAY = env("PAYMENT_GATEWAY", default="mock")
# ชำระด้วยบัตรต้องโหลด Omise.js จากเว็บ Omise (ข้อกำหนดความปลอดภัยบัตร) จึงปิดไว้จนกว่าจะอนุมัติ
PAYMENT_CARD_ENABLED = env.bool("PAYMENT_CARD_ENABLED", default=False)
SHIPPING_FEE = env.float("SHIPPING_FEE", default=0)
# ยกเลิกคำสั่งซื้อที่ไม่จ่ายเกินกี่ชั่วโมง และคืนสต็อก (0 = ไม่ยกเลิกอัตโนมัติ)
UNPAID_ORDER_HOURS = env.int("UNPAID_ORDER_HOURS", default=48)
FREE_SHIPPING_MIN = env.float("FREE_SHIPPING_MIN", default=0)
# เก็บเงินปลายทาง: ค่าส่งคงที่ต่อคำสั่งซื้อ ไม่ได้รับส่งฟรีตามยอดขั้นต่ำ
COD_ENABLED = env.bool("COD_ENABLED", default=True)
COD_SHIPPING_FEE = env.float("COD_SHIPPING_FEE", default=70)

# สมาชิก: ยอด PV ขั้นต่ำต่อเดือนเพื่อรับรายได้ตามแผน Affiliate
# ค่าคอมมิชชั่นยังไม่เปิด: ซ่อนข้อความเรื่องรายได้ (ระบบยังเก็บผู้แนะนำและ PV ไว้ใช้ตอนเปิด)
AFFILIATE_INCOME_ENABLED = env.bool("AFFILIATE_INCOME_ENABLED", default=False)
MEMBER_MONTHLY_PV_TARGET = env.int("MEMBER_MONTHLY_PV_TARGET", default=400)

# ---------------------------------------------------------------------------
# ถาม AI (Claude)
# ---------------------------------------------------------------------------
AI_MODEL = env("AI_MODEL", default="claude-opus-5-5")
AI_EFFORT = env("AI_EFFORT", default="high")          # low / medium / high / xhigh / max
AI_MAX_STEPS = env.int("AI_MAX_STEPS", default=8)      # จำนวนรอบเรียกเครื่องมือสูงสุดต่อคำถาม
AI_HOURLY_LIMIT = env.int("AI_HOURLY_LIMIT", default=30)  # คำถามต่อคนต่อชั่วโมง
AI_SQL_ROW_LIMIT = 200
AI_READONLY_ALIAS = "readonly"  # connection ที่ AI ใช้รัน SQL
AI_SQL_TIMEOUT_MS = 5000
# ราคาต่อ 1 ล้าน token (USD) ใช้ประมาณค่าใช้จ่าย: input, output, cache read (cache write = input x 1.25)
AI_PRICING = {
    "claude-opus-5-5": (4.00, 20.00, 0.20),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
    "claude-opus-4-8": (5.00, 25.00, 0.50),
}

# PDPA: ฉบับของนโยบายความเป็นส่วนตัว (เปลี่ยนเมื่อแก้เนื้อหานโยบาย ระบบจะบันทึกว่าใครยอมรับฉบับไหน)
PRIVACY_POLICY_VERSION = env("PRIVACY_POLICY_VERSION", default="2026-11-28")
