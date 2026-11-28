"""
ดูแล view rpt_* ระหว่าง migrate บน SQLite (เครื่อง dev)

SQLite แก้โครงตารางด้วยการสร้างตารางใหม่แล้วเปลี่ยนชื่อ ระหว่างนั้น view ที่อ้างตารางเดิมจะพัง
ทำให้ migrate ล้ม จึงลบ view ก่อน migrate แล้วสร้างใหม่หลัง migrate

PostgreSQL ไม่ต้องทำ: ALTER TABLE ทำได้ทั้งที่มี view อยู่ และถ้าลบ/สร้าง view ใหม่
สิทธิ์ GRANT ของ user herbline_ai จะหายไปด้วย
"""
import importlib

from django.db import connections
from django.db.migrations.recorder import MigrationRecorder

_VIEWS_MIGRATION = "0002_reporting_views"


def _views() -> dict[str, str]:
    # ใช้ SQL ชุดเดียวกับ migration (ไม่เขียนซ้ำสองที่)
    return importlib.import_module(f"apps.ai_analyst.migrations.{_VIEWS_MIGRATION}").VIEWS


def _sqlite(using: str):
    conn = connections[using]
    return conn if conn.vendor == "sqlite" else None


def drop_before_migrate(sender, using="default", **kwargs) -> None:
    conn = _sqlite(using)
    if conn is None:
        return
    with conn.cursor() as cursor:
        for name in _views():
            cursor.execute(f"DROP VIEW IF EXISTS {name}")


def create_after_migrate(sender, using="default", **kwargs) -> None:
    conn = _sqlite(using)
    if conn is None:
        return
    # ถ้า migration ที่สร้าง view ยังไม่ถูกรัน (เช่น migrate ย้อนกลับ) ไม่ต้องสร้าง
    if not MigrationRecorder(conn).migration_qs.filter(app="ai_analyst", name=_VIEWS_MIGRATION).exists():
        return
    with conn.cursor() as cursor:
        for name, sql in _views().items():
            cursor.execute(f"DROP VIEW IF EXISTS {name}")
            cursor.execute(f"CREATE VIEW {name} AS {sql}")
