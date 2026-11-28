"""
สร้างไฟล์ Excel (.xlsx)

ใช้ openpyxl แบบ write_only + .iterator() อ่านทีละชุด ไม่โหลดทั้งตารางเข้าหน่วยความจำ
(ข้อมูลระดับหลักหมื่นแถวสร้างเสร็จในไม่กี่วินาที ถ้าโตขึ้นมากค่อยย้ายไปทำใน Celery)
"""
from __future__ import annotations

from io import BytesIO

from django.utils import timezone
from openpyxl import Workbook

from apps.catalog.models import Product
from apps.members.models import Member
from apps.orders.models import Order, OrderItem

from .stats_selector import Period


def _book(title: str, header: list[str], rows) -> bytes:
    wb = Workbook(write_only=True)
    ws = wb.create_sheet(title)
    ws.append(header)
    for row in rows:
        ws.append(row)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _dt(value):
    return timezone.localtime(value).replace(tzinfo=None) if value else None


def orders_workbook(period: Period) -> bytes:
    qs = (
        Order.objects.filter(created_at__gte=period.start_dt, created_at__lte=period.end_dt)
        .values_list(
            "number", "created_at", "paid_at", "status", "payment_method", "full_name", "phone", "email",
            "province", "subtotal", "shipping_fee", "total", "total_pv", "referrer_code", "carrier", "tracking_number",
        )
        .order_by("created_at")
    )
    status = dict(Order.Status.choices)
    rows = (
        [r[0], _dt(r[1]), _dt(r[2]), status.get(r[3], r[3]), *r[4:9], float(r[9]), float(r[10]), float(r[11]),
         float(r[12]), *r[13:]]
        for r in qs.iterator(chunk_size=1000)
    )
    return _book("คำสั่งซื้อ", [
        "เลขที่", "วันที่สั่ง", "วันที่ชำระ", "สถานะ", "วิธีชำระ", "ชื่อ", "เบอร์", "อีเมล", "จังหวัด",
        "ราคาสินค้า", "ค่าส่ง", "ยอดรวม", "PV", "ผู้แนะนำ", "ขนส่ง", "เลขพัสดุ",
    ], rows)


def items_workbook(period: Period) -> bytes:
    qs = (
        OrderItem.objects.filter(order__created_at__gte=period.start_dt, order__created_at__lte=period.end_dt)
        .values_list("order__number", "order__created_at", "order__status", "sku", "product_name",
                     "unit_price", "quantity", "line_total", "unit_pv")
        .order_by("order__created_at", "id")
    )
    rows = (
        [r[0], _dt(r[1]), r[2], r[3], r[4], float(r[5]), r[6], float(r[7]), float(r[8]) * r[6]]
        for r in qs.iterator(chunk_size=2000)
    )
    return _book("รายการสินค้า", ["เลขที่", "วันที่", "สถานะ", "รหัสสินค้า", "สินค้า", "ราคา/ชิ้น", "จำนวน", "รวม", "PV รวม"], rows)


def products_workbook(period: Period) -> bytes:
    qs = Product.objects.values_list(
        "id", "sku", "name", "category__name", "price", "compare_at_price", "member_price", "pv", "stock", "is_active",
    ).order_by("category__sort_order", "sort_order")
    rows = (
        [r[0], r[1], r[2], r[3], float(r[4]), float(r[5]) if r[5] else None, float(r[6]) if r[6] else None,
         float(r[7]), r[8], "เปิดขาย" if r[9] else "ปิด"]
        for r in qs.iterator()
    )
    return _book("สินค้า", ["ID", "รหัส", "ชื่อสินค้า", "หมวด", "ราคา", "ราคาก่อนลด", "ราคาสมาชิก", "PV", "สต็อก", "สถานะ"], rows)


def members_workbook(period: Period) -> bytes:
    qs = Member.objects.values_list(
        "code", "user__first_name", "user__last_name", "phone", "user__email", "sponsor__code", "depth", "status", "created_at",
    ).order_by("created_at")
    rows = ([*r[:8], _dt(r[8])] for r in qs.iterator(chunk_size=2000))
    return _book("สมาชิก", ["รหัส", "ชื่อ", "นามสกุล", "เบอร์", "อีเมล", "ผู้แนะนำ", "ชั้น", "สถานะ", "วันที่สมัคร"], rows)
