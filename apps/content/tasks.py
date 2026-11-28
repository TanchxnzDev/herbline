from celery import shared_task

from .services.legacy_import_service import import_legacy_pages


@shared_task(time_limit=600)
def import_legacy_pages_task() -> dict[str, str]:
    """นำเข้าข้อความหน้าเนื้อหาจากเว็บเดิม (เรียก API ภายนอก จึงรันใน Celery)"""
    return import_legacy_pages()


@shared_task(time_limit=60 * 60, soft_time_limit=60 * 58)
def import_legacy_media_task(parts: list[str] | None = None) -> dict:
    """นำเข้าเคสรีวิว / งานวิจัย / รางวัล / ข่าว / รูปในหน้าเนื้อหา พร้อมไฟล์"""
    from .services.legacy_media_import_service import run

    return run(parts)
