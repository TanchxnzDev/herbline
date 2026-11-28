"""
เครื่องมือที่ Claude เรียกได้ (ทุกตัวอ่านอย่างเดียว ไม่คืนข้อมูลส่วนบุคคล)

- เครื่องมือสำเร็จรูป ใช้ selector เดียวกับหน้ารายงาน ตัวเลขจึงตรงกับหน้าหลังบ้าน
- run_sql สำหรับคำถามที่เครื่องมือสำเร็จรูปตอบไม่ได้ (ผ่าน sql_guard)
- show_chart / show_table ไม่ดึงข้อมูล แค่บอกหน้าเว็บว่าจะวาดกราฟ/ตารางอะไร
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.db.models import Count, Q, Sum
from django.utils import timezone

from apps.dashboard.selectors import stats_selector
from apps.members.models import Member
from apps.orders.models import Order

from . import sql_guard

DATE = {"type": "string", "description": "วันที่รูปแบบ YYYY-MM-DD (เวลาไทย)"}


def _strict(name: str, description: str, properties: dict) -> dict:
    return {
        "name": name,
        "description": description,
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        },
    }


# ลำดับและเนื้อหาต้องคงที่ (อยู่ในส่วนที่ cache ไว้) ห้ามใส่ค่าที่เปลี่ยนทุกครั้ง
TOOLS: list[dict] = [
    _strict(
        "get_sales_summary",
        "สรุปยอดขายที่ชำระเงินแล้วในช่วงวันที่: ยอดขาย จำนวนคำสั่งซื้อ ยอดเฉลี่ย จำนวนลูกค้า PV "
        "พร้อมเทียบช่วงก่อนหน้าที่ยาวเท่ากัน และยอดรายวัน (ช่วงไม่เกิน 92 วัน) หรือรายเดือน (ช่วงยาวกว่านั้น)",
        {"start_date": DATE, "end_date": DATE},
    ),
    _strict(
        "get_top_products",
        "สินค้าขายดีในช่วงวันที่ เรียงตามยอดขาย พร้อมจำนวนชิ้น",
        {"start_date": DATE, "end_date": DATE, "limit": {"type": "integer", "description": "จำนวนอันดับ 1-50"}},
    ),
    _strict(
        "get_sales_by_category",
        "ยอดขายและจำนวนชิ้นแยกตามหมวดสินค้าในช่วงวันที่",
        {"start_date": DATE, "end_date": DATE},
    ),
    _strict(
        "get_member_overview",
        "ภาพรวมสมาชิกของเดือน: จำนวนสมาชิกทั้งหมด สมาชิกใหม่ จำนวนคนที่ PV ถึงเป้ารายเดือน "
        "และ 10 อันดับรหัสสมาชิกที่มี PV สูงสุด (แสดงเฉพาะรหัส ไม่มีชื่อ)",
        {"month": {"type": "string", "description": "เดือนรูปแบบ YYYY-MM"}},
    ),
    _strict(
        "run_sql",
        "รัน SQL แบบอ่านอย่างเดียวบน view rpt_orders, rpt_order_items, rpt_products, rpt_members "
        "ใช้เมื่อเครื่องมืออื่นตอบไม่ได้ ได้ผลสูงสุด 200 แถว ใช้ JOIN (ห้ามคั่นตารางด้วย comma) "
        "ถ้า SQL ผิดจะได้ข้อความ error กลับมาให้แก้แล้วลองใหม่",
        {
            "query": {"type": "string", "description": "คำสั่ง SELECT เดียว"},
            "purpose": {"type": "string", "description": "สั้น ๆ ว่าดึงข้อมูลนี้ไปทำอะไร (แสดงให้พนักงานเห็น)"},
        },
    ),
    _strict(
        "show_chart",
        "แสดงกราฟประกอบคำตอบ ใช้เมื่อกราฟช่วยให้เห็นแนวโน้มหรือการเปรียบเทียบชัดขึ้น "
        "bar = เปรียบเทียบ, line = แนวโน้มตามเวลา, doughnut = สัดส่วนของชุดข้อมูลเดียว (เกิน 4 ส่วนจะรวมเป็น อื่น ๆ) "
        "ทุกชุดข้อมูลต้องเป็นหน่วยเดียวกัน (ห้ามรวมบาทกับจำนวนชิ้นในกราฟเดียว)",
        {
            "chart_type": {"type": "string", "enum": ["bar", "line", "doughnut"]},
            "title": {"type": "string"},
            "unit": {"type": "string", "description": "หน่วยของค่า เช่น บาท, ชิ้น, คน, PV"},
            "labels": {"type": "array", "items": {"type": "string"}, "description": "ไม่เกิน 60 รายการ"},
            "datasets": {
                "type": "array",
                "description": "1-4 ชุด",
                "items": {
                    "type": "object",
                    "properties": {"label": {"type": "string"}, "data": {"type": "array", "items": {"type": "number"}}},
                    "required": ["label", "data"],
                    "additionalProperties": False,
                },
            },
        },
    ),
    _strict(
        "show_table",
        "แสดงตารางประกอบคำตอบ (ไม่เกิน 50 แถว) ใช้กับรายการที่มีหลายคอลัมน์",
        {
            "title": {"type": "string"},
            "columns": {"type": "array", "items": {"type": "string"}},
            "rows": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}},
        },
    ),
]


@dataclass
class ToolContext:
    """สิ่งที่สะสมระหว่างตอบคำถามหนึ่งข้อ"""

    charts: list[dict] = field(default_factory=list)
    tables: list[dict] = field(default_factory=list)
    steps: list[dict] = field(default_factory=list)


class ToolError(ValueError):
    pass


def _period(start: str, end: str) -> stats_selector.Period:
    try:
        s, e = date.fromisoformat(start), date.fromisoformat(end)
    except ValueError as exc:
        raise ToolError("วันที่ต้องเป็นรูปแบบ YYYY-MM-DD") from exc
    if s > e:
        s, e = e, s
    if (e - s).days > 3 * 366:
        raise ToolError("ช่วงวันที่ยาวเกิน 3 ปี")
    return stats_selector.Period(s, e)


def _num(v):
    return float(v) if isinstance(v, Decimal) else v


def _sales_summary(start_date: str, end_date: str) -> dict:
    period = _period(start_date, end_date)
    current = stats_selector.summary(period)
    previous = stats_selector.summary(period.previous())
    out = {
        "period": [str(period.start), str(period.end)],
        "paid_orders_only": True,
        "current": {k: _num(v) for k, v in current.items()},
        "previous_period": {"range": [str(period.previous().start), str(period.previous().end)],
                            **{k: _num(v) for k, v in previous.items()}},
    }
    daily = stats_selector.daily_sales(period)
    if period.days <= 92:
        out["daily"] = [{"date": str(d["day"]), "revenue": _num(d["revenue"]), "orders": d["orders"]} for d in daily]
    else:
        months: dict[str, dict] = {}
        for d in daily:
            m = months.setdefault(d["day"].strftime("%Y-%m"), {"revenue": 0.0, "orders": 0})
            m["revenue"] += float(d["revenue"])
            m["orders"] += d["orders"]
        out["monthly"] = [{"month": k, **v} for k, v in months.items()]
    return out


def _top_products(start_date: str, end_date: str, limit: int) -> dict:
    period = _period(start_date, end_date)
    rows = stats_selector.top_products(period, limit=max(1, min(int(limit), 50)))
    return {"period": [str(period.start), str(period.end)],
            "products": [{"name": r["product_name"], "qty": r["qty"], "revenue": _num(r["revenue"])} for r in rows]}


def _sales_by_category(start_date: str, end_date: str) -> dict:
    period = _period(start_date, end_date)
    return {"period": [str(period.start), str(period.end)],
            "categories": [{"category": r["name"] or "(ไม่ระบุ)", "qty": r["qty"], "revenue": _num(r["revenue"])}
                           for r in stats_selector.sales_by_category(period)]}


def _member_overview(month: str) -> dict:
    try:
        first = date.fromisoformat(f"{month}-01")
    except ValueError as exc:
        raise ToolError("เดือนต้องเป็นรูปแบบ YYYY-MM") from exc
    last = (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    period = stats_selector.Period(first, last)
    target = Decimal(str(settings.MEMBER_MONTHLY_PV_TARGET))
    members = Member.objects.aggregate(
        total=Count("id", filter=Q(created_at__lte=period.end_dt)),
        new=Count("id", filter=Q(created_at__gte=period.start_dt, created_at__lte=period.end_dt)),
        active=Count("id", filter=Q(status=Member.Status.ACTIVE)),
    )
    pv_rows = list(
        Order.objects.filter(status__in=stats_selector.PAID, paid_at__gte=period.start_dt, paid_at__lte=period.end_dt,
                             user__member__isnull=False)
        .values("user__member__code")
        .annotate(pv=Sum("total_pv"), sales=Sum("total"))
        .order_by("-pv")
    )
    return {
        "month": month,
        "pv_target": float(target),
        "members_total": members["total"],
        "members_new": members["new"],
        "members_active_now": members["active"],
        "members_with_purchase": len(pv_rows),
        "members_reached_target": sum(1 for r in pv_rows if (r["pv"] or 0) >= target),
        "top_by_pv": [{"code": r["user__member__code"], "pv": _num(r["pv"]), "sales": _num(r["sales"])} for r in pv_rows[:10]],
    }


def _run_sql(query: str, purpose: str) -> dict:
    try:
        res = sql_guard.run(query)
    except sql_guard.SQLRejected as exc:
        raise ToolError(str(exc)) from exc
    return {"columns": res.columns, "rows": res.rows, "row_count": len(res.rows), "truncated": res.truncated}


def _show_chart(ctx: ToolContext, chart_type: str, title: str, unit: str, labels: list, datasets: list) -> dict:
    labels = [str(x)[:40] for x in labels][:60]
    datasets = [{"label": str(d["label"])[:60], "data": [float(v) for v in d["data"]][: len(labels)]} for d in datasets[:4]]
    if not labels or not datasets:
        raise ToolError("ต้องมี labels และ datasets อย่างน้อย 1 ชุด")
    if chart_type == "doughnut":
        # สัดส่วน: แสดง 3 อันดับแรก + รวมที่เหลือเป็น "อื่น ๆ" (สีแยกได้ชัดไม่เกิน 4 สี)
        pairs = sorted(zip(labels, datasets[0]["data"], strict=False), key=lambda x: x[1], reverse=True)
        if len(pairs) > 4:
            pairs = pairs[:3] + [("อื่น ๆ", sum(v for _, v in pairs[3:]))]
        labels = [k for k, _ in pairs]
        datasets = [{"label": datasets[0]["label"], "data": [v for _, v in pairs]}]
    ctx.charts.append({"type": chart_type, "title": title[:120], "unit": unit[:20], "labels": labels, "datasets": datasets})
    return {"ok": True, "chart_number": len(ctx.charts)}


def _show_table(ctx: ToolContext, title: str, columns: list, rows: list) -> dict:
    columns = [str(c)[:60] for c in columns][:12]
    rows = [[str(v)[:120] for v in r][: len(columns)] for r in rows[:50]]
    ctx.tables.append({"title": title[:120], "columns": columns, "rows": rows})
    return {"ok": True, "table_number": len(ctx.tables)}


_LABELS = {
    "get_sales_summary": "ดึงสรุปยอดขาย",
    "get_top_products": "ดึงสินค้าขายดี",
    "get_sales_by_category": "ดึงยอดขายตามหมวด",
    "get_member_overview": "ดึงภาพรวมสมาชิก",
    "run_sql": "ค้นข้อมูลด้วย SQL",
    "show_chart": "สร้างกราฟ",
    "show_table": "สร้างตาราง",
}


def execute(name: str, args: dict, ctx: ToolContext) -> tuple[str, bool]:
    """รันเครื่องมือ คืน (ผลลัพธ์เป็น JSON string, is_error) และบันทึกขั้นตอนไว้ใน ctx.steps"""
    started = timezone.now()
    step = {"tool": name, "label": _LABELS.get(name, name), "input": args}
    try:
        if name == "get_sales_summary":
            result = _sales_summary(**args)
        elif name == "get_top_products":
            result = _top_products(**args)
        elif name == "get_sales_by_category":
            result = _sales_by_category(**args)
        elif name == "get_member_overview":
            result = _member_overview(**args)
        elif name == "run_sql":
            result = _run_sql(**args)
            step["rows"] = result["row_count"]
        elif name == "show_chart":
            result = _show_chart(ctx, **args)
        elif name == "show_table":
            result = _show_table(ctx, **args)
        else:
            raise ToolError(f"ไม่มีเครื่องมือ {name}")
        is_error = False
    except (ToolError, TypeError, KeyError) as exc:
        result, is_error = {"error": str(exc)}, True
        step["error"] = str(exc)[:300]
    step["ms"] = int((timezone.now() - started).total_seconds() * 1000)
    ctx.steps.append(step)
    return json.dumps(result, ensure_ascii=False, default=str), is_error
