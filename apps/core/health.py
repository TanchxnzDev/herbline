"""
/healthz สำหรับ Docker healthcheck และระบบเฝ้าดูเว็บ

ตอบ 200 เมื่อฐานข้อมูลและ cache (Redis) ใช้ได้ ไม่งั้น 503
ไม่บอกรายละเอียด error (หน้านี้เปิดให้ทุกคนเรียกได้) ดูสาเหตุจาก log แทน
"""
import logging

from django.core.cache import cache
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

logger = logging.getLogger(__name__)


def _database() -> bool:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            return cursor.fetchone() == (1,)
    except Exception:
        logger.exception("healthz: database check failed")
        return False


def _cache() -> bool:
    try:
        cache.set("healthz", "1", 10)
        return cache.get("healthz") == "1"
    except Exception:
        logger.exception("healthz: cache check failed")
        return False


@never_cache
@require_GET
def healthz(request):
    checks = {"database": _database(), "cache": _cache()}
    ok = all(checks.values())
    return JsonResponse({"status": "ok" if ok else "error", **checks}, status=200 if ok else 503)
