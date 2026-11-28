"""
    python manage.py import_legacy_media                       # ทุกส่วน
    python manage.py import_legacy_media --only reviews news   # บางส่วน: reviews research awards news pages
"""
from django.core.management.base import BaseCommand

from apps.content.services.legacy_media_import_service import IMPORTERS
from apps.content.tasks import import_legacy_media_task


class Command(BaseCommand):
    help = "นำเข้าเคสรีวิว งานวิจัย รางวัล ข่าว และรูปในหน้าเนื้อหา จากเว็บเดิม"

    def add_arguments(self, parser):
        parser.add_argument("--only", nargs="*", choices=list(IMPORTERS))

    def handle(self, *args, **opts):
        result = import_legacy_media_task.delay(opts["only"] or None)
        if not result.ready():
            self.stdout.write(f"ส่งงานเข้า Celery แล้ว (task id {result.id})")
            return
        data = result.get()
        self.stdout.write(self.style.SUCCESS(
            f"สร้างใหม่ {data['created']} | อัปเดต {data['updated']} | ไฟล์ {data['files']}"
        ))
        for host, n in data["skipped_hosts"].items():
            self.stdout.write(f"  ข้ามไฟล์จาก {host}: {n} ไฟล์ (ยังไม่อนุญาตใน LEGACY_IMPORT_HOSTS)")
        for err in data["errors"]:
            self.stderr.write(f"  - {err}")
