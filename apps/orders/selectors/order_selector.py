from django.db.models import Prefetch

from apps.orders.models import Order, OrderItem, Payment


def get_order_by_public_id(public_id) -> Order | None:
    """หน้าคำสั่งซื้อ: รายการสินค้า + การชำระเงินล่าสุด"""
    return (
        Order.objects.filter(public_id=public_id)
        .prefetch_related(
            Prefetch("items", queryset=OrderItem.objects.select_related("product").only(
                "id", "order_id", "product_name", "unit_price", "quantity", "line_total",
                "product__id", "product__slug", "product__image",
            )),
            Prefetch("payments", queryset=Payment.objects.order_by("-created_at")),
        )
        .first()
    )


def get_latest_payment(order_id: int) -> Payment | None:
    return Payment.objects.filter(order_id=order_id).order_by("-created_at").first()


def get_order_for_email(order_id: int) -> Order | None:
    return Order.objects.filter(pk=order_id).prefetch_related("items").first()


def list_orders_for_user(user):
    return Order.objects.filter(user=user).only("public_id", "number", "status", "total", "created_at")
