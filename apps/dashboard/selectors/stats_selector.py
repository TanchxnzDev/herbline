"""
ตัวเลขสำหรับหน้าภาพรวมและรายงาน

ทุกฟังก์ชันใช้ aggregate / values ใน DB (ไม่ดึงทุกแถวมาบวกใน Python)
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.db.models import Count, DecimalField, F, Q, Sum
from django.db.models.functions import Coalesce, TruncDate
from django.utils import timezone

from apps.catalog.models import Product
from apps.members.models import Member
from apps.orders.models import Order, OrderItem

PAID = (Order.Status.PAID, Order.Status.PREPARING, Order.Status.SHIPPED, Order.Status.COMPLETED)
ZERO = Decimal("0")
_MONEY = DecimalField(max_digits=14, decimal_places=2)


def _aware(d: date, end: bool = False) -> datetime:
    return timezone.make_aware(datetime.combine(d, time.max if end else time.min))


@dataclass
class Period:
    start: date
    end: date  # รวมวันสุดท้าย

    @property
    def start_dt(self) -> datetime:
        return _aware(self.start)

    @property
    def end_dt(self) -> datetime:
        return _aware(self.end, end=True)

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    def previous(self) -> "Period":
        """ช่วงก่อนหน้าที่ยาวเท่ากัน (ใช้เทียบ % เพิ่ม/ลด)"""
        return Period(self.start - timedelta(days=self.days), self.start - timedelta(days=1))


def this_month() -> Period:
    today = timezone.localdate()
    return Period(today.replace(day=1), today)


def paid_orders(period: Period):
    return Order.objects.filter(status__in=PAID, paid_at__gte=period.start_dt, paid_at__lte=period.end_dt)


def summary(period: Period) -> dict:
    agg = paid_orders(period).aggregate(
        revenue=Coalesce(Sum("total"), ZERO, output_field=_MONEY),
        orders=Count("id"),
        pv=Coalesce(Sum("total_pv"), ZERO, output_field=_MONEY),
        customers=Count("email", distinct=True),
    )
    agg["avg_order"] = (agg["revenue"] / agg["orders"]) if agg["orders"] else ZERO
    return agg


def change_percent(current: Decimal, previous: Decimal) -> int | None:
    if not previous:
        return None
    return round((current - previous) / previous * 100)


def daily_sales(period: Period) -> list[dict]:
    """ยอดขายรายวัน (วันที่ไม่มียอดเติม 0 ให้กราฟต่อเนื่อง)"""
    rows = (
        paid_orders(period)
        .annotate(day=TruncDate("paid_at", tzinfo=timezone.get_current_timezone()))
        .values("day")
        .annotate(revenue=Sum("total"), orders=Count("id"))
        .order_by("day")
    )
    by_day = {r["day"]: r for r in rows}
    out = []
    for i in range(period.days):
        d = period.start + timedelta(days=i)
        r = by_day.get(d, {})
        out.append({"day": d, "revenue": r.get("revenue") or ZERO, "orders": r.get("orders") or 0})
    return out


def top_products(period: Period, limit: int = 10) -> list[dict]:
    return list(
        OrderItem.objects.filter(order__status__in=PAID, order__paid_at__gte=period.start_dt, order__paid_at__lte=period.end_dt)
        .values("product_id", "product_name")
        .annotate(qty=Sum("quantity"), revenue=Sum("line_total"))
        .order_by("-revenue")[:limit]
    )


def sales_by_category(period: Period) -> list[dict]:
    return list(
        OrderItem.objects.filter(order__status__in=PAID, order__paid_at__gte=period.start_dt, order__paid_at__lte=period.end_dt)
        .values(name=F("product__category__name"))
        .annotate(qty=Sum("quantity"), revenue=Sum("line_total"))
        .order_by("-revenue")
    )


def top_customers(period: Period, limit: int = 10) -> list[dict]:
    return list(
        paid_orders(period)
        .values("email", "full_name")
        .annotate(orders=Count("id"), revenue=Sum("total"))
        .order_by("-revenue")[:limit]
    )


def top_referrers(period: Period, limit: int = 10) -> list[dict]:
    """ผู้แนะนำที่สร้างยอดขายมากที่สุด (จาก referrer_code ในคำสั่งซื้อ)"""
    return list(
        paid_orders(period).exclude(referrer_code="")
        .values("referrer_code")
        .annotate(orders=Count("id"), revenue=Sum("total"), pv=Sum("total_pv"))
        .order_by("-revenue")[:limit]
    )


def overview() -> dict:
    today = timezone.localdate()
    day = Period(today, today)
    month = this_month()
    counts = Order.objects.aggregate(
        pending_payment=Count("id", filter=Q(status=Order.Status.PENDING_PAYMENT)),
        to_ship=Count("id", filter=Q(status__in=[Order.Status.PAID, Order.Status.PREPARING])),
    )
    return {
        "today": summary(day),
        "month": summary(month),
        "month_prev": summary(month.previous()),
        "counts": counts,
        "new_members_month": Member.objects.filter(created_at__gte=month.start_dt).count(),
        "low_stock": list(
            Product.objects.filter(is_active=True, track_stock=True, stock__lte=5)
            .only("id", "name", "stock").order_by("stock")[:8]
        ),
        "recent_orders": list(
            Order.objects.only("id", "number", "full_name", "total", "status", "created_at").order_by("-created_at")[:8]
        ),
        "chart": daily_sales(Period(today - timedelta(days=13), today)),
    }
