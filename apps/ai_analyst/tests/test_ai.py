"""
ทดสอบระบบถาม AI โดยจำลอง Claude (ไม่เรียก API จริง ไม่เสียเงิน)
"""
import sqlite3
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connections
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.ai_analyst.models import AIQuestion
from apps.ai_analyst.services import analyst_service, sql_guard, tools
from apps.catalog.models import Category, Product
from apps.orders.models import Order, OrderItem

User = get_user_model()


def block(type_, **kw):
    return SimpleNamespace(type=type_, **kw)


def reply(content, stop_reason="end_turn", model="claude-opus-5-5"):
    return SimpleNamespace(
        content=content, stop_reason=stop_reason, model=model,
        usage=SimpleNamespace(input_tokens=1000, output_tokens=200, cache_read_input_tokens=500, cache_creation_input_tokens=0),
    )


class FakeClient:
    """คืนคำตอบตามลำดับที่กำหนด และเก็บ request ไว้ตรวจ"""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        return self.replies.pop(0)


def seed_sales():
    cat = Category.objects.create(name="เสริมสุขภาพ", slug="health")
    p = Product.objects.create(category=cat, name="BELAX", slug="belax", price=Decimal("590"), pv=Decimal("50"))
    for i in range(2):
        o = Order.objects.create(
            number=f"HB{i}", payment_method="promptpay", total=Decimal("590"), total_pv=Decimal("50"),
            status=Order.Status.PAID, paid_at=timezone.now(), full_name="ลูกค้า ลับ", phone="0899999999",
            email="secret@example.com", address_line="1", subdistrict="a", district="b", province="นนทบุรี", postcode="11120",
        )
        OrderItem.objects.create(order=o, product=p, product_name="BELAX", unit_price=590, quantity=1, line_total=590)


# test DB เป็น SQLite ในหน่วยความจำ: เปิด 2 connection พร้อมกันจะล็อกตารางกัน
# จึงให้ AI ใช้ connection default ในการทดสอบ (production ใช้ user อ่านอย่างเดียวแยกต่างหาก)
@override_settings(AI_READONLY_ALIAS="default")
class SqlGuardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_sales()

    def test_reads_reporting_views(self):
        res = sql_guard.run("SELECT province, COUNT(*) AS n, SUM(total) AS s FROM rpt_orders GROUP BY province")
        self.assertEqual(res.columns, ["province", "n", "s"])
        self.assertEqual(res.rows[0][:2], ["นนทบุรี", 2])

    def test_views_have_no_personal_data(self):
        res = sql_guard.run("SELECT * FROM rpt_orders")
        flat = str(res.columns) + str(res.rows)
        for secret in ("0899999999", "secret@example.com", "ลูกค้า ลับ"):
            self.assertNotIn(secret, flat)

    def test_rejects(self):
        bad = [
            "SELECT * FROM auth_user",
            "DELETE FROM rpt_orders",
            "SELECT 1; DROP TABLE orders_order",
            "SELECT * FROM rpt_orders o, auth_user u",
            "WITH x AS (SELECT * FROM orders_order) SELECT * FROM x",
            "SELECT * FROM sqlite_master",
            "PRAGMA table_info(orders_order)",
        ]
        for sql in bad:
            with self.assertRaises(sql_guard.SQLRejected, msg=sql):
                sql_guard.run(sql)

    def test_sqlite_authorizer_is_second_wall(self):
        """ถ้าตัวตรวจข้อความพลาด ชั้น authorizer ของ SQLite ยังกันการอ่านตารางจริงได้"""
        if connections["default"].vendor != "sqlite":
            self.skipTest("sqlite only")
        with mock.patch.object(sql_guard, "validate", side_effect=lambda s: s):
            with self.assertRaises(sql_guard.SQLRejected):
                sql_guard.run("SELECT password FROM auth_user")
        # หลังรันเสร็จต้องถอด authorizer ออก ไม่กระทบ query อื่นของ Django
        self.assertTrue(User.objects.count() >= 0)

    @override_settings(AI_SQL_ROW_LIMIT=1)
    def test_row_limit(self):
        res = sql_guard.run("SELECT * FROM rpt_orders")
        self.assertEqual(len(res.rows), 1)
        self.assertTrue(res.truncated)


class ToolTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_sales()

    def test_sales_summary_matches_report(self):
        today = timezone.localdate().isoformat()
        out, err = tools.execute("get_sales_summary", {"start_date": today, "end_date": today}, tools.ToolContext())
        self.assertFalse(err)
        self.assertIn('"revenue": 1180.0', out)

    def test_bad_input_returns_error_not_exception(self):
        ctx = tools.ToolContext()
        out, err = tools.execute("get_top_products", {"start_date": "x", "end_date": "y", "limit": 5}, ctx)
        self.assertTrue(err)
        self.assertEqual(ctx.steps[0]["tool"], "get_top_products")

    def test_doughnut_folds_into_other(self):
        ctx = tools.ToolContext()
        tools.execute("show_chart", {"chart_type": "doughnut", "title": "t", "unit": "บาท",
                                     "labels": list("abcdef"), "datasets": [{"label": "x", "data": [6, 5, 4, 3, 2, 1]}]}, ctx)
        self.assertEqual(ctx.charts[0]["labels"], ["a", "b", "c", "อื่น ๆ"])
        self.assertEqual(ctx.charts[0]["datasets"][0]["data"], [6, 5, 4, 6])


@override_settings(CELERY_TASK_ALWAYS_EAGER=True, AI_MODEL="claude-opus-5-5", AI_EFFORT="high")
class AnalystFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_sales()
        cls.user = User.objects.create_user("staff", password="x", is_staff=True)
        cls.user.groups.add(Group.objects.get(name="ฝ่ายขาย"))

    def _ask(self, fake, question="ยอดขายวันนี้เท่าไร"):
        self.client.force_login(self.user)
        with mock.patch.object(analyst_service, "_client", return_value=fake), self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("ai:ask"), {"question": question})
        return AIQuestion.objects.latest("id")

    def test_tool_loop_answer_chart_and_cost(self):
        today = timezone.localdate().isoformat()
        fake = FakeClient([
            reply([block("thinking", thinking=""), block("tool_use", id="t1", name="get_sales_summary",
                                                         input={"start_date": today, "end_date": today})], "tool_use"),
            reply([block("tool_use", id="t2", name="show_chart", input={
                "chart_type": "bar", "title": "ยอดขาย", "unit": "บาท", "labels": ["วันนี้"],
                "datasets": [{"label": "ยอดขาย", "data": [1180]}]})], "tool_use"),
            reply([block("text", text="ยอดขายวันนี้ **฿1,180** 👍")]),
        ])
        q = self._ask(fake)
        self.assertEqual(q.status, AIQuestion.Status.DONE)
        self.assertIn("<strong>฿1,180</strong>", q.answer_html)
        self.assertNotIn("👍", q.answer)  # ตัดอิโมจิ
        self.assertEqual(len(q.charts), 1)
        self.assertEqual([s["tool"] for s in q.steps], ["get_sales_summary", "show_chart"])
        self.assertEqual((q.input_tokens, q.output_tokens, q.cache_read_tokens), (3000, 600, 1500))
        # 3000*4 + 600*20 + 1500*0.2 ต่อล้าน token
        self.assertEqual(q.cost_usd, Decimal("0.0243"))

        first = fake.calls[0]
        self.assertEqual(first["model"], "claude-opus-5-5")
        self.assertEqual(first["output_config"], {"effort": "high"})
        self.assertEqual(first["fallbacks"], "default")
        self.assertEqual(first["cache_control"], {"type": "ephemeral"})
        self.assertNotIn("thinking", first)  # Opus 5.5: ไม่ส่ง thinking (เปิดอัตโนมัติ)
        # system คงที่ (cache ได้) วันที่อยู่ใน messages
        self.assertNotIn(today, first["system"][0]["text"])
        self.assertIn(today, first["messages"][-1]["content"])
        # รอบสอง: ส่ง content เดิมกลับครบ (รวม thinking) + ผลเครื่องมือ
        second = fake.calls[1]["messages"]
        self.assertEqual(second[-2]["content"][0].type, "thinking")
        self.assertEqual(second[-1]["content"][0]["tool_use_id"], "t1")

    @override_settings(AI_MAX_STEPS=2)
    def test_stops_after_max_steps(self):
        loop = block("tool_use", id="t", name="get_member_overview", input={"month": "2026-11"})
        fake = FakeClient([reply([loop], "tool_use"), reply([loop], "tool_use"), reply([block("text", text="สรุป")])])
        q = self._ask(fake)
        self.assertEqual(q.answer, "สรุป")
        self.assertEqual(fake.calls[-1]["tool_choice"], {"type": "none"})
        self.assertEqual(fake.calls[0]["tool_choice"], {"type": "auto"})

    def test_refusal(self):
        q = self._ask(FakeClient([reply([], "refusal")]))
        self.assertEqual(q.status, AIQuestion.Status.DONE)
        self.assertIn("ไม่สามารถตอบ", q.answer)

    def test_missing_api_key_fails_gracefully(self):
        import anthropic
        import httpx2

        err = anthropic.AuthenticationError("bad key", response=httpx2.Response(401, request=httpx2.Request("POST", "https://x")), body=None)
        fake = FakeClient([])
        fake.beta.messages.create = mock.Mock(side_effect=err)
        q = self._ask(fake)
        self.assertEqual(q.status, AIQuestion.Status.FAILED)
        self.assertIn("ANTHROPIC_API_KEY", q.error)

    def test_follow_up_sends_history(self):
        fake = FakeClient([reply([block("text", text="คำตอบแรก")]), reply([block("text", text="คำตอบสอง")])])
        q1 = self._ask(fake, "คำถามแรก")
        with mock.patch.object(analyst_service, "_client", return_value=fake), self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("ai:ask"), {"question": "ถามต่อ", "conversation": q1.conversation_id},
                             headers={"HX-Request": "true"})
        msgs = fake.calls[1]["messages"]
        self.assertEqual([m["role"] for m in msgs], ["user", "assistant", "user"])
        self.assertEqual(msgs[1]["content"], "คำตอบแรก")

    def test_permissions_and_rate_limit(self):
        other = User.objects.create_user("content", password="x", is_staff=True)
        other.groups.add(Group.objects.get(name="คอนเทนต์"))
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse("ai:index")).status_code, 403)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("ai:index")).status_code, 200)
        with override_settings(AI_HOURLY_LIMIT=0):
            resp = self.client.post(reverse("ai:ask"), {"question": "x"}, headers={"HX-Request": "true"})
        self.assertContains(resp, "ไม่เกิน 0 คำถาม")

    def test_cannot_view_other_users_question(self):
        q = self._ask(FakeClient([reply([block("text", text="ok")])]))
        other = User.objects.create_user("o2", password="x", is_staff=True)
        other.groups.add(Group.objects.get(name="ฝ่ายขาย"))
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse("ai:question", args=[q.pk])).status_code, 404)
