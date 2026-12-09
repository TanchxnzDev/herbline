"""Settings สำหรับพัฒนาในเครื่อง"""
from .base import *  # noqa: F401,F403
from .base import env

DEBUG = env.bool("DEBUG", default=True)
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1", "[::1]"])

# ถ้าเครื่องยังไม่มี Redis ให้ตั้ง CELERY_TASK_ALWAYS_EAGER=True ใน .env
# งาน Celery จะรันทันทีใน process เดียวกัน (ใช้ตอน dev เท่านั้น)

# ในเครื่อง dev และเทสต์ไม่บังคับยืนยันตัวตน 2 ขั้น (production เปิดเสมอ ดู base.py)
STAFF_2FA_REQUIRED = env.bool("STAFF_2FA_REQUIRED", default=False)
