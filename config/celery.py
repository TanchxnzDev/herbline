"""Celery app: งานที่ใช้เวลานาน (อีเมล, AI, เรียก API ภายนอก, PDF) ต้องมาทำที่นี่"""
import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.local")

app = Celery("herbline")
# อ่านค่าทุกตัวที่ขึ้นต้นด้วย CELERY_ จาก Django settings
app.config_from_object("django.conf:settings", namespace="CELERY")
# หา tasks.py ในทุก app อัตโนมัติ
app.autodiscover_tasks()
