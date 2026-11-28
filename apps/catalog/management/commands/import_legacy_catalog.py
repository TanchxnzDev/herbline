"""
    python manage.py import_legacy_catalog                 # ทุกหมวด พร้อมรูป
    python manage.py import_legacy_catalog --category 1 2  # เฉพาะบางหมวด
    python manage.py import_legacy_catalog --no-images

ส่งงานเข้า Celery (ถ้า CELERY_TASK_ALWAYS_EAGER=True จะรันทันทีในเครื่อง)
"""
from django.core.management.base import BaseCommand

from apps.catalog.tasks import import_legacy_catalog_task


class Command(BaseCommand):
    help = "นำเข้าสินค้าและรูปจาก herblinebloom.com (ระบบเดิม)"

    def add_arguments(self, parser):
        parser.add_argument("--category", type=int, nargs="*", help="รหัสหมวดเดิม 1-6")
        parser.add_argument("--no-images", action="store_true")

    def handle(self, *args, **opts):
        async_result = import_legacy_catalog_task.delay(opts["category"] or None, not opts["no_images"])
        if not async_result.ready():
            self.stdout.write(f"ส่งงานเข้า Celery แล้ว (task id {async_result.id})")
            return
        data = async_result.get()
        self.stdout.write(self.style.SUCCESS(
            f"สร้างใหม่ {data['created']} | อัปเดต {data['updated']} | รูป {data['images']}"
        ))
        for err in data["errors"]:
            self.stderr.write(f"  - {err}")
