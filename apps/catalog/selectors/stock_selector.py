"""อ่านข้อมูลสต็อก: ประวัติ, สินค้าใกล้หมด, รายการให้เลือกตอนรับเข้า"""
from django.db.models import F, Q

from apps.catalog.models import Product, StockMovement

_MOVEMENT_FIELDS = (
    "id", "change", "balance_after", "reason", "reference", "note", "created_at",
    "product__id", "product__name", "product__sku", "order__id", "order__number", "created_by__username",
)


def movements(*, product_id: int | None = None, reason: str = "", q: str = ""):
    qs = StockMovement.objects.select_related("product", "order", "created_by").only(*_MOVEMENT_FIELDS)
    if product_id:
        qs = qs.filter(product_id=product_id)
    if reason:
        qs = qs.filter(reason=reason)
    if q:
        qs = qs.filter(Q(product__name__icontains=q) | Q(product__sku__icontains=q) | Q(reference__icontains=q))
    return qs.order_by("-created_at", "-id")


def recent_for_product(product_id: int, limit: int = 10) -> list[StockMovement]:
    return list(movements(product_id=product_id)[:limit])


def _low():
    return Product.objects.filter(is_active=True, track_stock=True, stock__lte=F("low_stock_level"))


def low_stock(limit: int | None = None) -> list[Product]:
    qs = _low().only("id", "name", "sku", "stock", "low_stock_level").order_by("stock", "name")
    return list(qs[:limit] if limit else qs)


def low_stock_count() -> int:
    return _low().count()


def tracked_product_choices() -> list[tuple[int, str]]:
    """ตัวเลือกสินค้าสำหรับฟอร์มรับเข้า (query เดียว ใช้ร่วมกันทุกแถวของฟอร์ม)"""
    rows = Product.objects.filter(track_stock=True).order_by("name").values_list("id", "name", "sku", "stock")
    return [(pk, f"{name}{f' [{sku}]' if sku else ''} (คงเหลือ {stock})") for pk, name, sku, stock in rows]
