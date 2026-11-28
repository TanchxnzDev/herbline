"""
View สำหรับ AI (ขึ้นต้นด้วย rpt_) ตัดข้อมูลส่วนบุคคลออกแล้ว:
ไม่มีชื่อ เบอร์โทร อีเมล ที่อยู่ ของลูกค้า/สมาชิก (ตาม PDPA)

AI อ่านได้เฉพาะ view เหล่านี้ (บังคับทั้งที่ตัวตรวจ SQL และสิทธิ์ของ user ฐานข้อมูล)
SQL ใช้รูปแบบมาตรฐาน รันได้ทั้ง SQLite และ PostgreSQL
"""
from django.db import migrations

VIEWS = {
    "rpt_orders": """
        SELECT o.id AS order_id, o.number, o.created_at, o.paid_at, o.status, o.payment_method,
               o.province, o.subtotal, o.shipping_fee, o.total, o.total_pv, o.referrer_code,
               CASE WHEN o.user_id IS NULL THEN 0 ELSE 1 END AS has_account,
               m.code AS member_code
        FROM orders_order o
        LEFT JOIN members_member m ON m.user_id = o.user_id
    """,
    "rpt_order_items": """
        SELECT i.id AS item_id, i.order_id, i.product_id, i.product_name, c.name AS category,
               i.quantity, i.unit_price, i.unit_pv, i.line_total
        FROM orders_orderitem i
        LEFT JOIN catalog_product p ON p.id = i.product_id
        LEFT JOIN catalog_category c ON c.id = p.category_id
    """,
    "rpt_products": """
        SELECT p.id AS product_id, p.sku, p.name, c.name AS category, p.price, p.compare_at_price,
               p.member_price, p.pv, p.stock, p.track_stock, p.is_active, p.is_featured,
               p.is_bestseller, p.created_at
        FROM catalog_product p
        JOIN catalog_category c ON c.id = p.category_id
    """,
    "rpt_members": """
        SELECT m.id AS member_id, m.code, s.code AS sponsor_code, m.depth, m.status, m.created_at,
               CASE WHEN m.line_user_id IS NULL THEN 0 ELSE 1 END AS has_line
        FROM members_member m
        LEFT JOIN members_member s ON s.id = m.sponsor_id
    """,
}


def create_views(apps, schema_editor):
    if schema_editor.connection.vendor == "sqlite":
        # SQLite: สร้างหลัง migrate เสร็จทั้งชุด (apps/ai_analyst/reporting_views.py)
        # ถ้าสร้างตรงนี้ migration ของตารางที่ view อ้างถึงซึ่งรันทีหลังจะล้ม
        return
    with schema_editor.connection.cursor() as cursor:
        for name, sql in VIEWS.items():
            cursor.execute(f"DROP VIEW IF EXISTS {name}")
            cursor.execute(f"CREATE VIEW {name} AS {sql}")


def drop_views(apps, schema_editor):
    with schema_editor.connection.cursor() as cursor:
        for name in VIEWS:
            cursor.execute(f"DROP VIEW IF EXISTS {name}")


class Migration(migrations.Migration):
    dependencies = [
        ("ai_analyst", "0001_initial"),
        ("orders", "0001_initial"),
        ("catalog", "0001_initial"),
        ("members", "0001_initial"),
    ]

    operations = [migrations.RunPython(create_views, drop_views)]
