"""งานเขียนข้อมูลสินค้า (สต็อก / สร้าง-แก้สินค้า)"""
from django.db import transaction
from django.db.models import F

from apps.catalog.models import Product
from apps.core.services.text_service import clean_html, unique_slug


class OutOfStockError(Exception):
    pass


@transaction.atomic
def adjust_stock(product_id: int, delta: int) -> int:
    """
    เพิ่ม/ลดสต็อกแบบปลอดภัยเมื่อมีคนซื้อพร้อมกัน (ล็อกแถวด้วย select_for_update)
    คืนค่าสต็อกใหม่, ถ้าลดจนติดลบจะ raise OutOfStockError
    """
    product = Product.objects.select_for_update().only("id", "stock", "track_stock").get(pk=product_id)
    if not product.track_stock:
        return product.stock
    if product.stock + delta < 0:
        raise OutOfStockError(f"สินค้า {product_id} คงเหลือ {product.stock}")
    Product.objects.filter(pk=product_id).update(stock=F("stock") + delta)
    return product.stock + delta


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
