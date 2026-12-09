"""
ถาม AI: พนักงานถามเป็นภาษาไทย -> Claude เรียกเครื่องมือดึงข้อมูล -> ตอบพร้อมกราฟ/ตาราง

ขั้นตอน
  view  : ask()  สร้าง AIQuestion แล้วส่งเข้า Celery (ไม่รอ AI ใน request)
  task  : run()  วนคุยกับ Claude ด้วย tool use จนได้คำตอบ (ไม่เกิน AI_MAX_STEPS รอบ)
  view  : หน้าเว็บ poll สถานะทุก 2 วินาที

ใช้ Anthropic Python SDK:
- model ค่าเริ่มต้น claude-opus-5-5 (ตั้งใน .env), effort ตาม AI_EFFORT
- prompt caching: system + tools คงที่ อยู่หน้าสุด, ค่าที่เปลี่ยน (วันที่/คำถาม) อยู่ใน messages
- server-side refusal fallback ("default") ให้ API สลับรุ่นอัตโนมัติถ้ารุ่นหลักปฏิเสธ
- ไม่บังคับ tool_choice (Opus 5.5 ไม่รองรับ any/tool) ใช้ auto และ none ในรอบสุดท้าย
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

import anthropic
import markdown
from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.ai_analyst.models import AIConversation, AIQuestion
from apps.core.services.text_service import clean_html, strip_emoji

from . import tools

logger = logging.getLogger(__name__)

FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_TOKENS = 16000
HISTORY_TURNS = 4  # จำคำถาม-คำตอบก่อนหน้าในชุดเดียวกันกี่ข้อ (ส่งเป็นข้อความ)

SYSTEM_PROMPT = """คุณคือผู้ช่วยวิเคราะห์ข้อมูลของร้าน Herbline Bloom (ผลิตและขายผลิตภัณฑ์สมุนไพร) ตอบพนักงานหลังบ้านเป็นภาษาไทย

ข้อมูลที่เข้าถึงได้มีเฉพาะผ่านเครื่องมือ ห้ามเดาตัวเลข ถ้าข้อมูลไม่พอให้บอกตรง ๆ ว่าขาดอะไร
ใช้เครื่องมือสำเร็จรูปก่อน (ตัวเลขตรงกับหน้ารายงาน) ใช้ run_sql เมื่อคำถามเฉพาะเจาะจงกว่านั้น

นิยามสำคัญ
- เก็บเงินปลายทาง (cod) นับเป็นยอดขายเมื่อมี paid_at (ได้รับเงินแล้ว)
- "ยอดขาย" นับเฉพาะคำสั่งซื้อที่ชำระเงินแล้ว: status เป็น paid, preparing, shipped, completed (ใช้ paid_at เป็นวันที่ขาย)
- สถานะอื่น: pending_payment = รอชำระ, cancelled = ยกเลิก
- PV คือคะแนนแผน Affiliate สมาชิกต้องมี PV อย่างน้อย {pv_target} ต่อเดือนจึงมีสิทธิ์รับรายได้
- เงินเป็นบาท แสดงแบบ ฿1,234

view สำหรับ run_sql ({dialect})
- rpt_orders(order_id, number, created_at, paid_at, status, payment_method[promptpay|card|cod], province, subtotal, shipping_fee, total, total_pv, referrer_code, has_account[0/1], member_code)
- rpt_order_items(item_id, order_id, product_id, product_name, category, quantity, unit_price, unit_pv, line_total)
- rpt_products(product_id, sku, name, category, price, compare_at_price, member_price, pv, stock, track_stock, is_active, is_featured, is_bestseller, created_at)
- rpt_members(member_id, code, sponsor_code, depth, status[active|suspended], created_at, has_line[0/1])
- เวลาใน created_at/paid_at เก็บเป็น UTC เวลาไทย = UTC+7 ระวังเรื่องนี้เมื่อจัดกลุ่มตามวัน (ถ้าทำได้ให้ใช้เครื่องมือสำเร็จรูปแทน)
- ไม่มีชื่อ เบอร์โทร อีเมล หรือที่อยู่ของลูกค้า/สมาชิก และห้ามพยายามหาข้อมูลส่วนบุคคล

วิธีตอบ
- ขึ้นต้นด้วยคำตอบตรงคำถามในประโยคแรก แล้วตามด้วยรายละเอียดที่จำเป็น กระชับ อ่านง่าย
- ใช้ markdown ได้ (หัวข้อย่อย รายการ ตัวหนา) ไม่ใช้อิโมจิ
- เรียก show_chart เมื่อกราฟช่วยให้เห็นแนวโน้มหรือเปรียบเทียบชัดขึ้น และ show_table เมื่อมีรายการหลายคอลัมน์ ไม่ต้องพิมพ์ตารางซ้ำในคำตอบ
- ถ้าสังเกตเห็นสิ่งที่ควรระวังหรือข้อเสนอแนะที่ทำได้จริง ให้บอกสั้น ๆ ท้ายคำตอบ"""


class AILimitError(Exception):
    pass


# ---------------------------------------------------------------------------
# ฝั่ง view
# ---------------------------------------------------------------------------
@transaction.atomic
def ask(user, question: str, conversation: AIConversation | None = None) -> AIQuestion:
    question = question.strip()[:2000]
    if not question:
        raise AILimitError("กรุณาพิมพ์คำถาม")
    since = timezone.now() - timedelta(hours=1)
    if AIQuestion.objects.filter(user=user, created_at__gte=since).count() >= settings.AI_HOURLY_LIMIT:
        raise AILimitError(f"ถามได้ไม่เกิน {settings.AI_HOURLY_LIMIT} คำถามต่อชั่วโมง")
    if conversation is None:
        conversation = AIConversation.objects.create(user=user, title=question[:200])
    else:
        AIConversation.objects.filter(pk=conversation.pk).update(updated_at=timezone.now())
    q = AIQuestion.objects.create(conversation=conversation, user=user, question=question, model=settings.AI_MODEL)
    from apps.ai_analyst.tasks import run_ai_question_task

    transaction.on_commit(lambda: run_ai_question_task.delay(q.pk))
    return q


# ---------------------------------------------------------------------------
# ฝั่ง Celery
# ---------------------------------------------------------------------------
@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read: int = 0
    cache_write: int = 0
    cost: Decimal = Decimal("0")

    def add(self, model: str, usage) -> None:
        inp = usage.input_tokens or 0
        out = usage.output_tokens or 0
        cr = getattr(usage, "cache_read_input_tokens", 0) or 0
        cw = getattr(usage, "cache_creation_input_tokens", 0) or 0
        self.input_tokens += inp
        self.output_tokens += out
        self.cache_read += cr
        self.cache_write += cw
        price_in, price_out, price_cache = settings.AI_PRICING.get(model, settings.AI_PRICING[settings.AI_MODEL])
        cost = (inp * price_in + cw * price_in * 1.25 + cr * price_cache + out * price_out) / 1_000_000
        self.cost += Decimal(str(round(cost, 6)))


def _client() -> anthropic.Anthropic:
    # SDK retry 429/5xx เอง 2 ครั้ง
    return anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY or None, timeout=120.0, max_retries=2)


def _history(q: AIQuestion) -> list[dict]:
    """คำถาม-คำตอบก่อนหน้าในชุดเดียวกัน ส่งเป็นข้อความธรรมดา (ไม่ส่ง thinking/tool เก่าซ้ำ)"""
    prev = (
        AIQuestion.objects.filter(conversation_id=q.conversation_id, status=AIQuestion.Status.DONE, created_at__lt=q.created_at)
        .only("question", "answer").order_by("-created_at")[:HISTORY_TURNS]
    )
    messages: list[dict] = []
    for p in reversed(list(prev)):
        messages.append({"role": "user", "content": p.question})
        messages.append({"role": "assistant", "content": p.answer or "(ไม่มีคำตอบ)"})
    return messages


def _system() -> list[dict]:
    from django.db import connections

    dialect = "PostgreSQL" if connections[settings.AI_READONLY_ALIAS].vendor == "postgresql" else "SQLite"
    text = SYSTEM_PROMPT.format(pv_target=settings.MEMBER_MONTHLY_PV_TARGET, dialect=dialect)
    return [{"type": "text", "text": text}]


def _save_progress(q: AIQuestion, ctx: tools.ToolContext) -> None:
    AIQuestion.objects.filter(pk=q.pk).update(steps=ctx.steps)


def run(question_id: int) -> None:
    q = AIQuestion.objects.select_related("conversation").get(pk=question_id)
    if q.is_finished:
        return
    AIQuestion.objects.filter(pk=q.pk).update(status=AIQuestion.Status.RUNNING)
    started = time.monotonic()
    ctx = tools.ToolContext()
    usage = Usage()
    model = settings.AI_MODEL
    try:
        answer, model = _converse(q, ctx, usage)
        status, error = AIQuestion.Status.DONE, ""
    except anthropic.AuthenticationError:
        answer, status, error = "", AIQuestion.Status.FAILED, "ยังไม่ได้ตั้งค่า ANTHROPIC_API_KEY หรือคีย์ไม่ถูกต้อง"
    except anthropic.RateLimitError:
        answer, status, error = "", AIQuestion.Status.FAILED, "มีการใช้งาน AI มากเกินไป กรุณาลองใหม่ในอีกสักครู่"
    except (anthropic.APIConnectionError, anthropic.APIStatusError) as exc:
        logger.exception("AI question %s failed", q.pk)
        answer, status, error = "", AIQuestion.Status.FAILED, f"เชื่อมต่อ AI ไม่สำเร็จ ({type(exc).__name__})"
    except anthropic.AnthropicError as exc:
        # เช่น ยังไม่มีคีย์เลย (SDK หา credential ไม่เจอ)
        logger.warning("AI question %s: %s", q.pk, exc)
        answer, status, error = "", AIQuestion.Status.FAILED, "ยังไม่ได้ตั้งค่า ANTHROPIC_API_KEY"

    answer = strip_emoji(answer)
    AIQuestion.objects.filter(pk=q.pk).update(
        status=status,
        answer=answer,
        answer_html=clean_html(markdown.markdown(answer, extensions=["tables", "sane_lists"])) if answer else "",
        charts=ctx.charts,
        tables=ctx.tables,
        steps=ctx.steps,
        error=error[:500],
        model=model,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cache_read_tokens=usage.cache_read,
        cache_write_tokens=usage.cache_write,
        cost_usd=usage.cost,
        duration_ms=int((time.monotonic() - started) * 1000),
        finished_at=timezone.now(),
    )


def _converse(q: AIQuestion, ctx: tools.ToolContext, usage: Usage) -> tuple[str, str]:
    client = _client()
    today = timezone.localdate()
    messages = _history(q) + [{
        "role": "user",
        # ค่าที่เปลี่ยนทุกครั้งอยู่ตรงนี้ (หลังส่วนที่ cache) ไม่ใส่ใน system
        "content": f"วันนี้คือ {today.isoformat()} ({today.strftime('%A')}) ตามเวลาประเทศไทย\n\nคำถาม: {q.question}",
    }]
    system = _system()
    model = settings.AI_MODEL

    for step in range(settings.AI_MAX_STEPS + 1):
        last_round = step == settings.AI_MAX_STEPS
        response = client.beta.messages.create(
            model=settings.AI_MODEL,
            max_tokens=MAX_TOKENS,
            system=system,
            tools=tools.TOOLS,
            tool_choice={"type": "none"} if last_round else {"type": "auto"},
            messages=messages,
            cache_control={"type": "ephemeral"},  # cache prefix ที่ยาวขึ้นทุกรอบของลูป
            output_config={"effort": settings.AI_EFFORT},
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )
        model = response.model or model
        usage.add(model, response.usage)

        if response.stop_reason == "refusal":
            return "ขออภัย ไม่สามารถตอบคำถามนี้ได้ ลองถามใหม่โดยเน้นเรื่องยอดขาย สินค้า หรือสมาชิก", model
        if response.stop_reason == "pause_turn":
            messages.append({"role": "assistant", "content": response.content})
            continue

        tool_uses = [b for b in response.content if b.type == "tool_use"]
        if not tool_uses:
            text = "\n\n".join(b.text for b in response.content if b.type == "text").strip()
            if response.stop_reason == "max_tokens":
                text += "\n\n(คำตอบยาวเกินกำหนดและถูกตัด)"
            return text or "ไม่พบคำตอบ", model

        # ส่ง content เดิมกลับทั้งหมด (รวม thinking / fallback block) ห้ามแก้ไข
        messages.append({"role": "assistant", "content": response.content})
        results = []
        for block in tool_uses:
            output, is_error = tools.execute(block.name, dict(block.input or {}), ctx)
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": output, "is_error": is_error})
        if step + 1 == settings.AI_MAX_STEPS:
            results.append({"type": "text", "text": "ใช้เครื่องมือครบจำนวนที่กำหนดแล้ว กรุณาสรุปคำตอบจากข้อมูลที่มีตอนนี้"})
        messages.append({"role": "user", "content": results})
        _save_progress(q, ctx)

    return "ไม่สามารถสรุปคำตอบได้ในจำนวนขั้นที่กำหนด", model


# ---------------------------------------------------------------------------
# สรุปการใช้งาน (แสดงในหน้า)
# ---------------------------------------------------------------------------
def month_usage() -> dict:
    start = timezone.localtime().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    agg = AIQuestion.objects.filter(created_at__gte=start).aggregate(
        cost=Sum("cost_usd"), input=Sum("input_tokens"), output=Sum("output_tokens"),
    )
    return {
        "questions": AIQuestion.objects.filter(created_at__gte=start).count(),
        "cost_usd": agg["cost"] or Decimal("0"),
        "tokens": (agg["input"] or 0) + (agg["output"] or 0),
    }
