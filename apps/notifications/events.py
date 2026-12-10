"""ชนิดเหตุการณ์ที่ส่งเข้ากลุ่ม LINE ได้ (เก็บเป็นรหัสใน LineGroup.events)"""

ORDER_CREATED = "order_created"
ORDER_PAID = "order_paid"
PAID_AFTER_CANCEL = "paid_after_cancel"
LOW_STOCK = "low_stock"
PRIVACY_REQUEST = "privacy_request"
DAILY_SUMMARY = "daily_summary"
TEST = "test"  # ปุ่มทดสอบในหลังบ้าน ส่งเฉพาะกลุ่มที่เลือก ไม่ต้องติ๊กรับ

CHOICES = [
    (ORDER_CREATED, "คำสั่งซื้อใหม่ (รวมเก็บเงินปลายทาง)"),
    (ORDER_PAID, "ลูกค้าจ่ายเงินแล้ว"),
    (PAID_AFTER_CANCEL, "เงินเข้าหลังยกเลิกคำสั่งซื้อ (ด่วน)"),
    (LOW_STOCK, "สินค้าใกล้หมด"),
    (PRIVACY_REQUEST, "คำขอข้อมูลส่วนบุคคล (PDPA)"),
    (DAILY_SUMMARY, "สรุปยอดประจำวัน 21:00"),
]
LABELS = dict(CHOICES) | {TEST: "ข้อความทดสอบ"}
SUBSCRIBABLE = [key for key, _ in CHOICES]
# ค่าเริ่มต้นตอนอนุมัติกลุ่มใหม่
DEFAULT_EVENTS = [ORDER_CREATED, ORDER_PAID, PAID_AFTER_CANCEL, DAILY_SUMMARY]
