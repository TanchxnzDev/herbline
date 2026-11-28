"""
การดึงข้อมูลสินค้าสำหรับหน้าร้าน

- ใช้ select_related("category") ทุกครั้งที่ต้องแสดงชื่อหมวด (กัน N+1)
- รายการสินค้าใช้ .only() ดึงเฉพาะฟิลด์ที่การ์ดสินค้าใช้ ไม่ดึง description ยาว ๆ
"""
from django.db.models import Count, F, Prefetch, Q, QuerySet

from apps.catalog.models import Category, Product, ProductImage

# ฟิลด์ที่ product card ต้องใช้
CARD_FIELDS = (
    "id", "name", "slug", "price", "compare_at_price", "image",
    "stock", "track_stock", "is_bestseller", "category__name", "category__slug",
)

SORT_OPTIONS = {
    "default": ("sort_order", "id"),
    "price_asc": ("price", "id"),
    "price_desc": ("-price", "id"),
    "newest": ("-created_at",),
    "name": ("name",),
}


def list_categories() -> QuerySet[Category]:
    """หมวดที่เปิดอยู่ พร้อมจำนวนสินค้าที่เปิดขาย (query เดียว)"""
    return (
        Category.objects.filter(is_active=True)
        .annotate(product_count=Count("products", filter=Q(products__is_active=True)))
        .only("id", "name", "slug", "sort_order")
        .order_by("sort_order", "id")
    )


def get_category(slug: str) -> Category | None:
    return Category.objects.filter(is_active=True, slug=slug).only("id", "name", "slug", "description").first()


def list_products(
    *,
    category: Category | None = None,
    query: str = "",
    sort: str = "default",
    on_sale: bool = False,
    bestseller: bool = False,
) -> QuerySet[Product]:
    qs = Product.objects.filter(is_active=True, category__is_active=True).select_related("category")
    if category is not None:
        qs = qs.filter(category=category)
    if query:
        q = query.strip()
        qs = qs.filter(Q(name__icontains=q) | Q(sku__iexact=q) | Q(short_description__icontains=q))
    if bestseller:
        qs = qs.filter(is_bestseller=True)
    if on_sale:
        qs = qs.filter(compare_at_price__gt=F("price"))
    return qs.only(*CARD_FIELDS).order_by(*SORT_OPTIONS.get(sort, SORT_OPTIONS["default"]))


def list_featured_products(limit: int = 8) -> list[Product]:
    """สินค้าแนะนำ ถ้ายังไม่ได้ตั้งค่าไว้เลย ใช้สินค้าลำดับต้น ๆ แทน (หน้าแรกจะได้ไม่ว่าง)"""
    base = (
        Product.objects.filter(is_active=True, category__is_active=True)
        .select_related("category")
        .only(*CARD_FIELDS)
        .order_by("sort_order", "id")
    )
    featured = list(base.filter(is_featured=True)[:limit])
    return featured or list(base.exclude(image="")[:limit])


def get_product_detail(slug: str) -> Product | None:
    """หน้ารายละเอียดสินค้า: หมวด + แกลเลอรีรูป ใน 2 query"""
    return (
        Product.objects.filter(is_active=True, category__is_active=True, slug=slug)
        .select_related("category")
        .prefetch_related(Prefetch("images", queryset=ProductImage.objects.order_by("sort_order", "id")))
        .first()
    )


def list_related_products(product: Product, limit: int = 4) -> QuerySet[Product]:
    return (
        Product.objects.filter(is_active=True, category_id=product.category_id)
        .exclude(pk=product.pk)
        .select_related("category")
        .only(*CARD_FIELDS)
        .order_by("-is_bestseller", "sort_order", "id")[:limit]
    )
