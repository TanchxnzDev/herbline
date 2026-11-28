"""รายการในหลังบ้านพร้อมตัวกรอง (ดึงเฉพาะฟิลด์ที่ตารางใช้)"""
from __future__ import annotations

from datetime import date

from django.contrib.auth import get_user_model
from django.db.models import Count, F, Prefetch, Q

from apps.catalog.models import Category, Product
from apps.content.models import Article, Page, ResearchDoc, ReviewCase
from apps.members.models import Member
from apps.orders.models import Order, OrderItem, Payment

User = get_user_model()


# ---------------------------------------------------------------------------
# คำสั่งซื้อ
# ---------------------------------------------------------------------------
def orders(*, q: str = "", status: str = "", date_from: date | None = None, date_to: date | None = None):
    qs = Order.objects.only(
        "id", "public_id", "number", "full_name", "phone", "total", "total_pv", "status",
        "payment_method", "created_at", "tracking_number",
    )
    if q:
        qs = qs.filter(
            Q(number__icontains=q) | Q(full_name__icontains=q) | Q(phone__icontains=q)
            | Q(email__icontains=q) | Q(tracking_number__icontains=q)
        )
    if status:
        qs = qs.filter(status=status)
    if date_from:
        qs = qs.filter(created_at__date__gte=date_from)
    if date_to:
        qs = qs.filter(created_at__date__lte=date_to)
    return qs.order_by("-created_at")


def order_status_counts() -> dict:
    return dict(Order.objects.values_list("status").annotate(n=Count("id")).values_list("status", "n"))


def order_detail(order_id: int) -> Order | None:
    return (
        Order.objects.select_related("user__member")
        .prefetch_related(
            Prefetch("items", queryset=OrderItem.objects.select_related("product").only(
                "id", "order_id", "product_name", "sku", "unit_price", "unit_pv", "quantity", "line_total",
                "product__id", "product__image", "product__slug",
            )),
            Prefetch("payments", queryset=Payment.objects.order_by("-created_at")),
        )
        .filter(pk=order_id)
        .first()
    )


def orders_for_print(ids: list[int]):
    return Order.objects.filter(pk__in=ids).prefetch_related("items").order_by("created_at")


# ---------------------------------------------------------------------------
# สินค้า
# ---------------------------------------------------------------------------
def products(*, q: str = "", category: str = "", state: str = ""):
    qs = Product.objects.select_related("category").only(
        "id", "name", "sku", "slug", "price", "member_price", "pv", "stock", "track_stock", "low_stock_level", "image",
        "is_active", "is_featured", "is_bestseller", "category__name",
    )
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(sku__icontains=q))
    if category:
        qs = qs.filter(category__slug=category)
    if state == "active":
        qs = qs.filter(is_active=True)
    elif state == "inactive":
        qs = qs.filter(is_active=False)
    elif state == "low_stock":
        qs = qs.filter(track_stock=True, stock__lte=F("low_stock_level"))
    elif state == "no_pv":
        qs = qs.filter(pv=0)
    return qs.order_by("category__sort_order", "sort_order", "id")


def categories():
    return Category.objects.only("id", "name", "slug").order_by("sort_order")


# ---------------------------------------------------------------------------
# สมาชิก
# ---------------------------------------------------------------------------
def members(*, q: str = "", status: str = ""):
    qs = Member.objects.select_related("user", "sponsor").annotate(direct=Count("referrals")).only(
        "id", "code", "phone", "status", "created_at", "line_user_id", "line_display_name",
        "user__first_name", "user__last_name", "user__email", "sponsor__code",
    )
    if q:
        qs = qs.filter(
            Q(code__icontains=q) | Q(phone__icontains=q) | Q(user__first_name__icontains=q)
            | Q(user__last_name__icontains=q) | Q(user__email__icontains=q) | Q(legacy_code__iexact=q)
        )
    if status:
        qs = qs.filter(status=status)
    return qs.order_by("-created_at")


def member_detail(member_id: int) -> Member | None:
    return Member.objects.select_related("user", "sponsor__user").filter(pk=member_id).first()


# ---------------------------------------------------------------------------
# เนื้อหา
# ---------------------------------------------------------------------------
def articles(q: str = ""):
    qs = Article.objects.only("id", "title", "slug", "published_at", "is_published", "cover")
    return qs.filter(title__icontains=q) if q else qs


def pages():
    return Page.objects.only("id", "title", "slug", "is_published", "updated_at").order_by("sort_order")


def review_cases(tag: str = ""):
    qs = ReviewCase.objects.select_related("tag").only("id", "title", "image", "is_published", "tag__name", "sort_order")
    return qs.filter(tag__slug=tag) if tag else qs


def research_docs():
    return ResearchDoc.objects.only("id", "title", "file", "external_url", "is_published", "sort_order")


# ---------------------------------------------------------------------------
# พนักงาน
# ---------------------------------------------------------------------------
def staff_users():
    return User.objects.filter(is_staff=True).prefetch_related("groups").only(
        "id", "username", "first_name", "last_name", "email", "is_active", "is_superuser", "last_login",
    ).order_by("username")
