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


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_low_stock_alert_task(self, product_id: int) -> None:
    """อีเมลแจ้งคลังสินค้าเมื่อสินค้าลดลงถึงระดับแจ้งเตือน"""
    from django.conf import settings
    from django.core.mail import send_mail
    from django.urls import reverse

    from apps.catalog.models import Product
    from apps.catalog.services import stock_service

    product = Product.objects.filter(pk=product_id).only("id", "name", "sku", "stock", "low_stock_level", "track_stock").first()
    # ระหว่างรอคิว อาจมีคนรับของเข้าแล้ว ไม่ต้องแจ้ง
    if product is None or not product.is_low_stock:
        return
    to = stock_service.alert_recipients()
    if not to:
        return
    url = settings.SITE_URL + reverse("dashboard:product_edit", args=[product.pk])
    body = (f"{product.name}{f' ({product.sku})' if product.sku else ''} เหลือ {product.stock} ชิ้น "
            f"(ตั้งแจ้งเตือนไว้ที่ {product.low_stock_level})\n\nรับสินค้าเข้า: {url}\n")
    try:
        send_mail(f"สินค้าใกล้หมด: {product.name} เหลือ {product.stock}", body, settings.DEFAULT_FROM_EMAIL, to)
    except OSError as exc:
        raise self.retry(exc=exc) from exc
