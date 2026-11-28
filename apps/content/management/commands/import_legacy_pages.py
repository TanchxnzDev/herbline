from django.core.management.base import BaseCommand

from apps.content.tasks import import_legacy_pages_task


class Command(BaseCommand):
    help = "นำเข้าข้อความหน้าเกี่ยวกับเรา / ทฤษฎี / โรงงาน / แผนรายได้ จากเว็บเดิม"

    def handle(self, *args, **opts):
        result = import_legacy_pages_task.delay()
        if not result.ready():
            self.stdout.write(f"ส่งงานเข้า Celery แล้ว (task id {result.id})")
            return
        for slug, status in result.get().items():
            self.stdout.write(f"{slug}: {status}")
