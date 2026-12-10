"""
การเปลี่ยนสต็อกทุกแบบต้องผ่านไฟล์นี้ เพื่อให้มีประวัติ (StockMovement) ครบทุกครั้ง

- ล็อกแถวสินค้า (select_for_update) ก่อนอ่านยอด: ลูกค้า 2 คนกดซื้อชิ้นสุดท้ายพร้อมกัน จะได้แค่คนเดียว
- สินค้าที่ไม่ได้เปิด "ตัดสต็อก" ขายได้ไม่จำกัด จึงไม่บันทึกการขาย/ยกเลิก
- เมื่อยอดลดลงจนถึงระดับแจ้งเตือน ส่งอีเมลหาคลังสินค้า (ส่งครั้งเดียวตอนข้ามเส้น ไม่ส่งทุกออเดอร์)
"""
from __future__ import annotations

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction

from apps.catalog.models import Product, StockMovement

R = StockMovement.Reason
ALERT_ROLES = ("ผู้ดูแลระบบ", "คลังสินค้า")


class StockError(Exception):
    pass


class OutOfStockError(StockError):
    pass


@transaction.atomic
def move(product_id: int, change: int, *, reason: str, user=None, order=None,
         reference: str = "", note: str = "") -> int:
    """เพิ่ม/ลดสต็อก + บันทึกประวัติ คืนยอดคงเหลือใหม่"""
    product = (Product.objects.select_for_update()
               .only("id", "name", "stock", "track_stock", "low_stock_level").get(pk=product_id))
    if not product.track_stock:
        if reason in (R.SALE, R.CANCEL):
            return product.stock
        raise StockError(f"{product.name} ไม่ได้เปิดตัดสต็อก (เปิดได้ที่หน้าแก้สินค้า)")
    if change == 0:
        return product.stock
    new = product.stock + change
    if new < 0:
        raise OutOfStockError(f"{product.name} คงเหลือ {product.stock}")
    # ถือล็อกแถวอยู่ เขียนค่าตรง ๆ ได้ (ไม่ต้องใช้ F())
    Product.objects.filter(pk=product_id).update(stock=new)
    StockMovement.objects.create(
        product_id=product_id, change=change, balance_after=new, reason=reason,
        order=order, reference=(reference or (order.number if order else ""))[:60], note=note[:255],
        created_by=user if user and user.is_authenticated else None,
    )
    if change < 0 and product.stock > product.low_stock_level >= new:
        from apps.catalog.tasks import send_low_stock_alert_task
        from apps.notifications import events as line_events
        from apps.notifications.services import notify_service

        transaction.on_commit(lambda: send_low_stock_alert_task.delay(product_id))
        notify_service.notify(line_events.LOW_STOCK, product_id)
    return new


@transaction.atomic
def set_count(product_id: int, counted: int, *, user, note: str = "", reason: str = R.COUNT) -> int:
    """ตั้งยอดตามที่นับได้จริง ระบบบันทึกส่วนต่าง (เช่น ระบบบอก 10 นับได้ 8 = -2)"""
    if counted < 0:
        raise StockError("จำนวนต้องไม่ติดลบ")
    current = Product.objects.select_for_update().values_list("stock", flat=True).get(pk=product_id)
    return move(product_id, counted - current, reason=reason, user=user, note=note)


@transaction.atomic
def receive(lines: list[tuple[int, int]], *, user, reference: str = "", note: str = "") -> int:
    """รับสินค้าเข้าหลายรายการพร้อมกัน ถ้ารายการไหนผิด ไม่บันทึกเลยสักรายการ"""
    if not lines:
        raise StockError("ยังไม่ได้ใส่สินค้า")
    for product_id, qty in lines:
        if qty <= 0:
            raise StockError("จำนวนรับเข้าต้องมากกว่า 0")
        move(product_id, qty, reason=R.RECEIVE, user=user, reference=reference, note=note)
    return len(lines)


def sell(order) -> None:
    """ตัดสต็อกตามรายการในตะกร้า/คำสั่งซื้อ (เรียกใน transaction ของการสร้างคำสั่งซื้อ)"""
    for product_id, qty in order.items.exclude(product=None).values_list("product_id", "quantity"):
        move(product_id, -qty, reason=R.SALE, order=order)


def restore(order, *, user=None) -> None:
    """คืนสต็อกเมื่อยกเลิกคำสั่งซื้อ"""
    for product_id, qty in order.items.exclude(product=None).values_list("product_id", "quantity"):
        move(product_id, qty, reason=R.CANCEL, order=order, user=user)


def alert_recipients() -> list[str]:
    """STOCK_ALERT_EMAILS ใน .env ถ้าไม่ได้ตั้ง ส่งหาพนักงานบทบาทผู้ดูแลระบบ/คลังสินค้าที่มีอีเมล"""
    if settings.STOCK_ALERT_EMAILS:
        return list(settings.STOCK_ALERT_EMAILS)
    return list(
        get_user_model().objects.filter(is_active=True, is_staff=True, groups__name__in=ALERT_ROLES)
        .exclude(email="").values_list("email", flat=True).distinct()
    )
