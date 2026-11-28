from celery import shared_task

from .services.legacy_import_service import import_legacy_catalog


@shared_task(bind=True, time_limit=60 * 30, soft_time_limit=60 * 28)
def import_legacy_catalog_task(self, category_ids: list[int] | None = None, with_images: bool = True) -> dict:
    """นำเข้าสินค้าจากเว็บเดิม (ใช้เวลาหลายนาที จึงต้องรันเบื้องหลัง)"""
    result = import_legacy_catalog(category_ids=category_ids, with_images=with_images)
    return {
        "created": result.created,
        "updated": result.updated,
        "images": result.images,
        "errors": result.errors[:50],
    }
