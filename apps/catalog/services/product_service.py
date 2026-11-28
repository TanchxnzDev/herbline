"""งานเขียนข้อมูลสินค้า (สร้าง-แก้สินค้า) ส่วนสต็อกอยู่ที่ stock_service"""
from apps.catalog.models import Product
from apps.core.services.text_service import clean_html, unique_slug


def prepare_product_fields(data: dict, *, instance: Product | None = None) -> dict:
    """ทำความสะอาดข้อมูลก่อนบันทึก: ล้าง HTML และสร้าง slug ถ้ายังไม่มี"""
    data = dict(data)
    if "description" in data:
        data["description"] = clean_html(data["description"])
    if not data.get("slug") and not (instance and instance.slug):
        fallback = f"p-{data.get('legacy_id') or data.get('sku') or 'item'}"
        data["slug"] = unique_slug(
            Product, data.get("name", ""), fallback=fallback, exclude_pk=instance.pk if instance else None
        )
    return data
