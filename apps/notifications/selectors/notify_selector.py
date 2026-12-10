"""ดึงข้อมูลที่การ์ดแจ้งเตือนต้องใช้ (query น้อยที่สุด) และรายการสำหรับหน้าหลังบ้าน"""
from datetime import datetime, time

from django.db.models import Count, Prefetch, Q, Sum
from django.utils import timezone

from apps.catalog.models import Product
from apps.notifications.models import LineGroup, LineNotification
from apps.orders.models import Order, OrderItem, Payment
from apps.privacy.models import DataRequest


def get_order(order_id: int) -> Order | None:
    """คำสั่งซื้อ + รายการสินค้า + รูปสินค้า ใน 2 query"""
    items = OrderItem.objects.select_related("product").only(
        "order_id", "product_name", "quantity", "product__image",
    ).order_by("id")
    return (
        Order.objects.filter(pk=order_id)
        .only("id", "number", "status", "payment_method", "full_name", "phone", "address_line", "subdistrict",
              "district", "province", "postcode", "note", "total", "shipping_fee", "created_at", "paid_at")
        .prefetch_related(Prefetch("items", queryset=items))
        .first()
    )


def get_payment(payment_id: int) -> Payment | None:
    return Payment.objects.select_related("order").only(
        "id", "amount", "charge_id", "method", "order__id", "order__number", "order__full_name", "order__phone",
    ).filter(pk=payment_id).first()


def get_product(product_id: int) -> Product | None:
    return Product.objects.only("id", "name", "sku", "stock", "low_stock_level", "image").filter(pk=product_id).first()


def get_data_request(request_id: int) -> DataRequest | None:
    return DataRequest.objects.only("id", "kind", "member_code", "due_at", "created_at").filter(pk=request_id).first()


def daily_summary(day=None) -> dict:
    """ตัวเลขของวัน (เวลาไทย) ใน 1 query: สั่งซื้อวันนี้ / จ่ายแล้ววันนี้ / ยังรอจ่าย / ยกเลิก / รอเก็บเงินปลายทาง"""
    day = day or timezone.localdate()
    tz = timezone.get_current_timezone()
    start = timezone.make_aware(datetime.combine(day, time.min), tz)
    end = timezone.make_aware(datetime.combine(day, time.max), tz)
    created = Q(created_at__range=(start, end))
    paid = Q(paid_at__range=(start, end))
    row = Order.objects.aggregate(
        orders=Count("id", filter=created),
        paid_count=Count("id", filter=paid),
        paid_total=Sum("total", filter=paid),
        pending=Count("id", filter=created & Q(status=Order.Status.PENDING_PAYMENT, payment_method__in=["promptpay", "card"])),
        cod_open=Count("id", filter=created & Q(payment_method=Order.PaymentMethod.COD, paid_at__isnull=True)
                       & ~Q(status=Order.Status.CANCELLED)),
        cancelled=Count("id", filter=created & Q(status=Order.Status.CANCELLED)),
    )
    return {"day": day, **{k: (v or 0) for k, v in row.items()}}


def approved_groups_for(event: str) -> list[LineGroup]:
    """กลุ่มที่อนุมัติแล้วและติ๊กรับเหตุการณ์นี้ (กรองใน Python เพราะ JSON contains ไม่รองรับใน SQLite)"""
    groups = LineGroup.objects.filter(status=LineGroup.Status.APPROVED).only("id", "group_id", "events", "show_full_customer", "status")
    return [g for g in groups if g.wants(event)]


def list_groups():
    return LineGroup.objects.select_related("approved_by").annotate(
        sent_count=Count("notifications", filter=Q(notifications__status=LineNotification.Status.SENT)),
    )


def recent_notifications(limit: int = 50):
    return LineNotification.objects.select_related("group").only(
        "id", "event", "reference", "status", "attempts", "error", "created_at", "sent_at", "group__name", "group__group_id",
    )[:limit]
