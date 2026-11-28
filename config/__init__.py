# โหลด Celery พร้อม Django เพื่อให้ @shared_task ใช้ app นี้
from .celery import app as celery_app

__all__ = ("celery_app",)
