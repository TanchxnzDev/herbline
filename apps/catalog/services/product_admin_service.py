"""งานของพนักงานกับสินค้า: บันทึก + แก้หลายรายการ (บันทึก AuditLog)"""
from __future__ import annotations

from decimal import Decimal

from django.db import transaction
from django.db.models import FileField

from apps.catalog.models import Product, ProductImage, StockMovement
from apps.catalog.services import stock_service
from apps.core.services import audit_service
from apps.core.services.text_service import clean_html, unique_slug

BULK_ACTIONS = {
    "activate": ("เปิดขาย", {"is_active": True}),
    "deactivate": ("ปิดขาย", {"is_active": False}),
    "feature": ("ตั้งเป็นสินค้าแนะนำ", {"is_featured": True}),
    "unfeature": ("เลิกเป็นสินค้าแนะนำ", {"is_featured": False}),
    "bestseller": ("ตั้งเป็นสินค้าขายดี", {"is_bestseller": True}),
    "unbestseller": ("เลิกเป็นสินค้าขายดี", {"is_bestseller": False}),
}


@transaction.atomic
def save_product(instance: Product, data: dict, *, user, new_images=()) -> Product:
    """data = form.cleaned_data (ไม่รวมไฟล์แกลเลอรี)"""
    is_new = instance.pk is None
    # ยอดสต็อกเปลี่ยนผ่าน stock_service เท่านั้น (สินค้าใหม่: ยอดตั้งต้น)
    opening_stock = data.pop("stock", 0) or 0
    if is_new:
        instance.stock = 0
    if "description" in data:
        data["description"] = clean_html(data["description"])
    changes = {} if is_new else audit_service.diff(instance, data)
    for field, value in data.items():
        # ช่องไฟล์: ฟอร์มส่ง False มาเมื่อกด 'ล้างไฟล์' -> เก็บเป็นค่าว่าง
        if value is False and isinstance(instance._meta.get_field(field), FileField):
            value = ""
        setattr(instance, field, value)
    if not instance.slug:
        instance.slug = unique_slug(Product, instance.name, fallback=f"p-{instance.sku or 'new'}")
    instance.save()
    if new_images:
        start = instance.images.count()
        ProductImage.objects.bulk_create(
            ProductImage(product=instance, image=f, alt=instance.name, sort_order=start + i)
            for i, f in enumerate(new_images, start=1)
        )
    audit_service.log(user, "product.create" if is_new else "product.update", instance, changes)
    if is_new and instance.track_stock and opening_stock > 0:
        stock_service.move(instance.pk, opening_stock, reason=StockMovement.Reason.INITIAL, user=user)
        instance.stock = opening_stock
    return instance


@transaction.atomic
def bulk_action(product_ids: list[int], action: str, *, user) -> int:
    if action not in BULK_ACTIONS:
        raise ValueError("คำสั่งไม่ถูกต้อง")
    label, values = BULK_ACTIONS[action]
    count = Product.objects.filter(pk__in=product_ids).update(**values)
    for product in Product.objects.filter(pk__in=product_ids).only("id", "name"):
        audit_service.log(user, f"product.bulk.{action}", product, values)
    return count


@transaction.atomic
def bulk_update_prices(rows: dict[int, dict], *, user, counts: dict[int, int] | None = None) -> int:
    """
    แก้ราคา / ราคาสมาชิก / PV หลายรายการจากตารางเดียว
    counts = ยอดสต็อกที่พิมพ์ในตาราง ถือเป็นยอดตรวจนับ บันทึกส่วนต่างเป็นประวัติสต็อก
    """
    products = Product.objects.in_bulk(list(rows))
    changed = []
    counted = 0
    for pk, stock in (counts or {}).items():
        product = products.get(pk)
        if product and product.track_stock and stock != product.stock:
            stock_service.set_count(pk, stock, user=user, note="แก้จากตารางสินค้า")
            counted += 1
    for pk, values in rows.items():
        product = products.get(pk)
        if product is None:
            continue
        diff = audit_service.diff(product, values)
        if not diff:
            continue
        for field, value in values.items():
            setattr(product, field, value)
        changed.append(product)
        audit_service.log(user, "product.quick_edit", product, diff)
    Product.objects.bulk_update(changed, ["price", "member_price", "pv"])
    return len(changed) + counted


def parse_decimal(value: str) -> Decimal | None:
    value = (value or "").replace(",", "").strip()
    if value == "":
        return None
    return Decimal(value)


@transaction.atomic
def delete_image(image_id: int, *, user) -> None:
    img = ProductImage.objects.select_related("product").get(pk=image_id)
    audit_service.log(user, "product.image.delete", img.product, {"image": img.image.name})
    img.delete()
