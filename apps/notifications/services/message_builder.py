"""
สร้างข้อความ Flex Message (การ์ด) ของแต่ละเหตุการณ์

หลัก PDPA: ค่าเริ่มต้นไม่ส่งชื่อเต็ม เบอร์เต็ม ที่อยู่ อีเมล เข้ากลุ่ม (show_full=False)
ถ้าต้องการรายละเอียดให้กดปุ่มเข้าหลังบ้าน (ต้องล็อกอิน + ยืนยัน 2 ขั้น)
ไม่ใส่อิโมจิตามแนวทางของระบบ
"""
import re

from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from apps.orders.models import Order

GREEN = "#6BB252"
GREEN_DARK = "#364127"
ORANGE = "#F95F09"
RED = "#D93025"
GREY = "#50555E"
INK = "#2B313B"
MUTED = "#8D9197"
IMAGE_TYPES = (".jpg", ".jpeg", ".png")  # LINE รับรูปเฉพาะ JPEG/PNG


def _site(path: str) -> str:
    return f"{settings.SITE_URL.rstrip('/')}{path}"


def _https(url: str) -> bool:
    return url.startswith("https://")


def baht(value) -> str:
    return f"฿{value:,.2f}"


def thai_dt(dt) -> str:
    if not dt:
        return "-"
    dt = timezone.localtime(dt)
    return f"{dt:%d/%m}/{dt.year + 543} {dt:%H:%M}"


def mask_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    return f"{digits[:3]}-xxx-{digits[-4:]}" if len(digits) >= 7 else "xxx"


def short_name(full_name: str) -> str:
    """ธัชพรรณ กาล้อม -> ธัชพรรณ ก."""
    parts = (full_name or "").split()
    if not parts:
        return "-"
    return parts[0] if len(parts) == 1 else f"{parts[0]} {parts[-1][0]}."


def image_url(field) -> str | None:
    """URL รูปสำหรับ LINE: ต้องเป็น https และ JPEG/PNG ไม่งั้นไม่ใส่รูป (การ์ดยังส่งได้)"""
    if not field:
        return None
    name = field.name.lower()
    url = _site(field.url)
    return url if name.endswith(IMAGE_TYPES) and _https(url) else None


def _row(label: str, value: str, *, bold: bool = False, color: str = INK, label_flex: int = 3) -> dict:
    # ชื่อแถวขึ้นบรรทัดใหม่ได้ (ไม่ถูกตัดเป็น ...) ถ้าชื่อยาวให้ส่ง label_flex มากขึ้น
    return {
        "type": "box", "layout": "baseline", "spacing": "md",
        "contents": [
            {"type": "text", "text": label, "size": "sm", "color": MUTED, "flex": label_flex, "wrap": True},
            {"type": "text", "text": value or "-", "size": "sm", "color": color, "flex": 10 - label_flex, "wrap": True,
             **({"weight": "bold"} if bold else {})},
        ],
    }


def card(*, title: str, color: str, rows: list[tuple], alt_text: str, image: str | None = None,
         button: tuple[str, str] | None = None, subtitle: str = "", label_flex: int = 3) -> dict:
    header = [{"type": "text", "text": title, "color": "#FFFFFF", "weight": "bold", "size": "lg", "wrap": True}]
    if subtitle:
        header.append({"type": "text", "text": subtitle, "color": "#FFFFFFCC", "size": "xs", "wrap": True})
    bubble = {
        "type": "bubble",
        "header": {"type": "box", "layout": "vertical", "backgroundColor": color, "paddingAll": "16px", "contents": header},
        "body": {"type": "box", "layout": "vertical", "spacing": "sm",
                 "contents": [_row(r[0], r[1], label_flex=label_flex, **(r[2] if len(r) > 2 else {})) for r in rows]},
    }
    if image:
        bubble["hero"] = {"type": "image", "url": image, "size": "full", "aspectRatio": "20:13",
                          "aspectMode": "fit", "backgroundColor": "#FFFFFF"}
    if button and button[1].startswith(("https://", "http://")):
        bubble["footer"] = {"type": "box", "layout": "vertical", "contents": [{
            "type": "button", "style": "primary", "color": GREEN, "height": "sm",
            "action": {"type": "uri", "label": button[0], "uri": button[1]},
        }]}
    return {"type": "flex", "altText": alt_text[:400], "contents": bubble}


# ---------------------------------------------------------------------------
# แต่ละเหตุการณ์ (show_full: กลุ่มนั้นเปิด "แสดงข้อมูลลูกค้าเต็ม")
# ---------------------------------------------------------------------------
def _items_text(order: Order) -> str:
    items = list(order.items.all())
    if not items:
        return "-"
    head = ", ".join(f"{i.product_name} x{i.quantity}" for i in items[:3])
    more = f" และอีก {len(items) - 3} รายการ" if len(items) > 3 else ""
    return f"{head}{more} (รวม {sum(i.quantity for i in items)} ชิ้น)"


def _first_image(order: Order) -> str | None:
    for item in order.items.all():
        if item.product and item.product.image:
            url = image_url(item.product.image)
            if url:
                return url
    return None


def _customer_rows(order: Order, show_full: bool) -> list[tuple]:
    if show_full:
        return [("ลูกค้า", order.full_name), ("โทร", order.phone),
                ("ที่อยู่", f"{order.address_line} {order.subdistrict} {order.district} {order.province} {order.postcode}")]
    return [("ลูกค้า", short_name(order.full_name)), ("โทร", mask_phone(order.phone)), ("จังหวัด", order.province)]


def _order_button(order: Order) -> tuple[str, str]:
    return ("เปิดในหลังบ้าน", _site(reverse("dashboard:order_detail", args=[order.pk])))


def order_created(order: Order, *, show_full: bool) -> dict:
    cod = order.payment_method == Order.PaymentMethod.COD
    pay = "เก็บเงินปลายทาง" if cod else f"{order.get_payment_method_display()} (รอลูกค้าจ่าย)"
    rows = [("เลขที่", order.number, {"bold": True}), *_customer_rows(order, show_full),
            ("สินค้า", _items_text(order)), ("ยอดรวม", baht(order.total), {"bold": True}),
            ("ชำระเงิน", pay), ("เวลา", thai_dt(order.created_at))]
    if order.note:
        rows.append(("หมายเหตุ", order.note[:200]))
    return card(
        title="คำสั่งซื้อใหม่ (เก็บเงินปลายทาง)" if cod else "คำสั่งซื้อใหม่",
        color=ORANGE if cod else GREEN, rows=rows, image=_first_image(order), button=_order_button(order),
        alt_text=f"คำสั่งซื้อใหม่ {order.number} {baht(order.total)}{' เก็บเงินปลายทาง' if cod else ''}",
    )


def order_paid(order: Order, *, show_full: bool) -> dict:
    rows = [("เลขที่", order.number, {"bold": True}), *_customer_rows(order, show_full)[:2],
            ("สินค้า", _items_text(order)), ("ยอดที่จ่าย", baht(order.total), {"bold": True, "color": GREEN_DARK}),
            ("ช่องทาง", order.get_payment_method_display()), ("จ่ายเมื่อ", thai_dt(order.paid_at))]
    return card(title="ลูกค้าจ่ายเงินแล้ว", subtitle="เตรียมจัดส่งได้", color=GREEN_DARK, rows=rows,
                image=_first_image(order), button=_order_button(order),
                alt_text=f"จ่ายเงินแล้ว {order.number} {baht(order.total)}")


def paid_after_cancel(payment, *, show_full: bool) -> dict:
    order = payment.order
    rows = [("เลขที่", order.number, {"bold": True}),
            ("ลูกค้า", order.full_name if show_full else short_name(order.full_name)),
            ("โทร", order.phone if show_full else mask_phone(order.phone)),
            ("ยอดเงินเข้า", baht(payment.amount), {"bold": True, "color": RED}),
            ("อ้างอิง Omise", payment.charge_id or "-"),
            ("ต้องทำ", "คืนเงินลูกค้า หรือสร้างคำสั่งซื้อใหม่แล้วส่งของ")]
    return card(title="ด่วน: เงินเข้าหลังยกเลิกคำสั่งซื้อ", color=RED, rows=rows, button=_order_button(order), label_flex=4,
                alt_text=f"ด่วน เงินเข้าหลังยกเลิก {order.number} {baht(payment.amount)}")


def low_stock(product, *, show_full: bool = False) -> dict:
    rows = [("สินค้า", product.name, {"bold": True}), ("รหัส", product.sku or "-"),
            ("คงเหลือ", f"{product.stock} ชิ้น", {"bold": True, "color": RED if product.stock <= 0 else ORANGE}),
            ("แจ้งเมื่อต่ำกว่า", f"{product.low_stock_level} ชิ้น")]
    return card(title="สินค้าใกล้หมด" if product.stock > 0 else "สินค้าหมด", color=ORANGE, rows=rows, label_flex=4,
                image=image_url(product.image),
                button=("เปิดหน้าสินค้า", _site(reverse("dashboard:product_edit", args=[product.pk]))),
                alt_text=f"สินค้าใกล้หมด {product.name} เหลือ {product.stock}")


def privacy_request(req, *, show_full: bool = False) -> dict:
    rows = [("ประเภท", req.get_kind_display(), {"bold": True}), ("สมาชิก", req.member_code or "-"),
            ("ขอเมื่อ", thai_dt(req.created_at)), ("ต้องตอบภายใน", thai_dt(req.due_at), {"bold": True})]
    return card(title="คำขอข้อมูลส่วนบุคคล (PDPA)", subtitle="กฎหมายกำหนดให้ตอบภายใน 30 วัน", color=GREY, rows=rows, label_flex=4,
                button=("เปิดคำขอ", _site(reverse("dashboard:privacy_detail", args=[req.pk]))),
                alt_text=f"คำขอข้อมูลส่วนบุคคล {req.get_kind_display()}")


def daily_summary(data: dict, *, show_full: bool = False) -> dict:
    day = data["day"]
    rows = [("คำสั่งซื้อวันนี้", f"{data['orders']} รายการ", {"bold": True}),
            ("ชำระแล้ววันนี้", f"{data['paid_count']} รายการ"),
            ("ยอดที่ชำระแล้ว", baht(data["paid_total"]), {"bold": True, "color": GREEN_DARK}),
            ("ยังรอลูกค้าจ่าย", f"{data['pending']} รายการ"),
            ("รอเก็บเงินปลายทาง", f"{data['cod_open']} รายการ"),
            ("ยกเลิก", f"{data['cancelled']} รายการ")]
    return card(title="สรุปยอดประจำวัน", subtitle=f"{day:%d/%m}/{day.year + 543}", color=GREEN_DARK, rows=rows, label_flex=6,
                button=("ดูรายงาน", _site(reverse("dashboard:reports"))),
                alt_text=f"สรุปยอด {day:%d/%m}: {data['orders']} คำสั่งซื้อ ชำระแล้ว {baht(data['paid_total'])}")


def test_message(group_name: str) -> dict:
    return card(title="ทดสอบการแจ้งเตือน", color=GREEN, rows=[
        ("กลุ่ม", group_name or "-"), ("สถานะ", "เชื่อมต่อกับระบบ Herbline แล้ว"), ("เวลา", thai_dt(timezone.now())),
    ], button=("เปิดหลังบ้าน", _site(reverse("dashboard:line"))), alt_text="ทดสอบการแจ้งเตือนจาก Herbline")


def text(message: str) -> dict:
    return {"type": "text", "text": message[:5000]}
