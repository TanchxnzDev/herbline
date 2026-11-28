"""ข้อมูลสำหรับหน้าบัญชีสมาชิก"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from django.conf import settings
from django.db.models import Count, Q, Sum
from django.utils import timezone

from apps.members.models import Member
from apps.orders.models import Order

PAID_STATUSES = (Order.Status.PAID, Order.Status.PREPARING, Order.Status.SHIPPED, Order.Status.COMPLETED)


def get_member(user) -> Member | None:
    if not user.is_authenticated:
        return None
    return Member.objects.select_related("user", "sponsor__user").filter(user=user).first()


def is_active_member(user) -> bool:
    """ใช้ตัดสินว่าได้ราคาสมาชิกหรือไม่ (query เบา ๆ ครั้งเดียว)"""
    return user.is_authenticated and Member.objects.filter(user=user, status=Member.Status.ACTIVE).exists()


def month_start(now: datetime | None = None) -> datetime:
    now = timezone.localtime(now or timezone.now())
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


@dataclass
class DashboardStats:
    month_pv: Decimal
    pv_target: Decimal
    month_sales: Decimal
    order_count: int
    direct_count: int
    team_count: int

    @property
    def pv_percent(self) -> int:
        if not self.pv_target:
            return 100
        return min(100, int(self.month_pv / self.pv_target * 100))

    @property
    def pv_remaining(self) -> Decimal:
        return max(Decimal("0"), self.pv_target - self.month_pv)


def dashboard_stats(member: Member) -> DashboardStats:
    start = month_start()
    orders = Order.objects.filter(user_id=member.user_id).aggregate(
        count=Count("id"),
        month_pv=Sum("total_pv", filter=Q(status__in=PAID_STATUSES, paid_at__gte=start)),
        month_sales=Sum("total", filter=Q(status__in=PAID_STATUSES, paid_at__gte=start)),
    )
    team = Member.objects.filter(path__startswith=member.path).exclude(pk=member.pk).aggregate(
        total=Count("id"), direct=Count("id", filter=Q(sponsor_id=member.pk)),
    )
    return DashboardStats(
        month_pv=orders["month_pv"] or Decimal("0"),
        pv_target=Decimal(str(settings.MEMBER_MONTHLY_PV_TARGET)),
        month_sales=orders["month_sales"] or Decimal("0"),
        order_count=orders["count"],
        direct_count=team["direct"],
        team_count=team["total"],
    )


def list_direct_referrals(member: Member):
    """ทีมชั้นแรก พร้อมจำนวนทีมใต้แต่ละคน"""
    return (
        Member.objects.filter(sponsor=member)
        .select_related("user")
        .annotate(team_size=Count("referrals"))
        .only("id", "code", "created_at", "status", "line_display_name", "user__first_name", "user__last_name")
        .order_by("-created_at")
    )


def list_recent_orders(member: Member, limit: int = 20):
    return (
        Order.objects.filter(user_id=member.user_id)
        .only("public_id", "number", "status", "total", "total_pv", "created_at")
        .order_by("-created_at")[:limit]
    )
