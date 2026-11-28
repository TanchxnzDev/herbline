"""
รัน SQL ที่ AI เขียน แบบปลอดภัย (หลายชั้น)

1. ตรวจข้อความ: ต้องเป็น SELECT/WITH คำสั่งเดียว ไม่มีคำสั่งแก้ข้อมูล อ้างได้เฉพาะ view rpt_*
2. รันบน connection "readonly" (SQLite เปิดแบบ mode=ro / PostgreSQL ใช้ user ที่อ่านได้อย่างเดียว)
3. SQLite: authorizer ของ sqlite3 ปฏิเสธการอ่านตารางที่ไม่ใช่ rpt_* ทุกกรณี
   PostgreSQL: SET TRANSACTION READ ONLY + statement_timeout
4. จำกัดจำนวนแถวและเวลา
"""
from __future__ import annotations

import re
import sqlite3
import time
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

import sqlparse
from django.conf import settings
from django.db import connections, transaction

ALLOWED_VIEWS = {"rpt_orders", "rpt_order_items", "rpt_products", "rpt_members"}
_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|attach|detach|pragma|vacuum|grant|revoke|copy|truncate"
    r"|into|call|exec|execute|load_extension|reindex|analyze|begin|commit|rollback|savepoint|lock|listen|notify"
    r"|pg_sleep|pg_read_file|pg_ls_dir|lo_import|lo_export|dblink|sqlite_master|sqlite_schema|information_schema|pg_catalog)\b",
    re.I,
)
_TABLE_REF = re.compile(r"\b(?:from|join)\s+([a-zA-Z_][\w.\"]*)", re.I)
_CTE_NAME = re.compile(r"(?:\bwith\b|,)\s*([a-zA-Z_]\w*)\s+as\s*\(", re.I)


class SQLRejected(ValueError):
    pass


@dataclass
class SQLResult:
    columns: list[str]
    rows: list[list]
    truncated: bool


def validate(sql: str) -> str:
    sql = sqlparse.format(sql, strip_comments=True).strip().rstrip(";").strip()
    if not sql:
        raise SQLRejected("ไม่มีคำสั่ง SQL")
    if len(sqlparse.split(sql)) != 1 or ";" in sql:
        raise SQLRejected("รันได้ทีละคำสั่งเดียว")
    first = sql.split(None, 1)[0].lower()
    if first not in ("select", "with"):
        raise SQLRejected("อนุญาตเฉพาะ SELECT")
    if m := _FORBIDDEN.search(sql):
        raise SQLRejected(f"ใช้คำว่า '{m.group(1)}' ไม่ได้")
    ctes = {n.lower() for n in _CTE_NAME.findall(sql)}
    for ref in _TABLE_REF.findall(sql):
        name = ref.strip('"').split(".")[-1].strip('"').lower()
        if name not in ALLOWED_VIEWS and name not in ctes:
            raise SQLRejected(f"อ่านได้เฉพาะ {', '.join(sorted(ALLOWED_VIEWS))} (พบ {ref})")
    # FROM a, b (คั่นด้วย comma) ตรวจด้วย regex ไม่ครบ จึงห้ามไปเลย ให้ใช้ JOIN แทน
    if re.search(r"\bfrom\s+[\w\"]+(?:\s+(?:as\s+)?\w+)?\s*,", sql, re.I):
        raise SQLRejected("ใช้ JOIN แทนการคั่นตารางด้วย comma")
    return sql


def _sqlite_authorizer(action, arg1, arg2, db_name, source):
    """อนุญาตอ่านเฉพาะ view rpt_* (และตารางที่ view เหล่านั้นอ้างถึง)"""
    if action == sqlite3.SQLITE_SELECT or action == sqlite3.SQLITE_FUNCTION:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ:
        table = (arg1 or "").lower()
        if table in ALLOWED_VIEWS or (source or "").lower() in ALLOWED_VIEWS or table.startswith("sqlite_temp"):
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_DENY


def _jsonable(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, bytes):
        return None
    return value


def run(sql: str) -> SQLResult:
    sql = validate(sql)
    limit = settings.AI_SQL_ROW_LIMIT
    alias = settings.AI_READONLY_ALIAS
    conn = connections[alias]
    conn.ensure_connection()
    if conn.vendor == "sqlite":
        raw = conn.connection
        deadline = time.monotonic() + settings.AI_SQL_TIMEOUT_MS / 1000
        raw.set_authorizer(_sqlite_authorizer)
        raw.set_progress_handler(lambda: int(time.monotonic() > deadline), 10_000)
        try:
            with conn.cursor() as cur:
                cur.execute(sql)
                rows = cur.fetchmany(limit + 1)
                columns = [d[0] for d in cur.description or []]
        except Exception as exc:  # noqa: BLE001 - ส่งข้อความกลับให้ AI แก้ SQL เอง
            raise SQLRejected(f"SQL error: {exc}") from exc
        finally:
            raw.set_authorizer(None)
            raw.set_progress_handler(None, 0)
    else:
        try:
            with transaction.atomic(using=alias), conn.cursor() as cur:
                cur.execute("SET TRANSACTION READ ONLY")
                cur.execute(f"SET LOCAL statement_timeout = {int(settings.AI_SQL_TIMEOUT_MS)}")
                cur.execute(sql)
                rows = cur.fetchmany(limit + 1)
                columns = [d[0] for d in cur.description or []]
        except Exception as exc:  # noqa: BLE001
            raise SQLRejected(f"SQL error: {exc}") from exc
    return SQLResult(
        columns=columns,
        rows=[[_jsonable(v) for v in r] for r in rows[:limit]],
        truncated=len(rows) > limit,
    )
