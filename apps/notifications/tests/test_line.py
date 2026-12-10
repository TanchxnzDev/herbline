import base64
import hashlib
import hmac
import json
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.catalog.models import Category, Product
from apps.notifications import events
from apps.notifications.models import LineGroup, LineNotification
from apps.notifications.selectors import notify_selector
from apps.notifications.services import group_service, line_api, notify_service
from apps.notifications.services import message_builder as mb
from apps.orders.models import Order, OrderItem

User = get_user_model()
SECRET = "test-channel-secret"
LINE_ON = dict(LINE_BOT_ENABLED=True, LINE_BOT_CHANNEL_SECRET=SECRET, LINE_BOT_CHANNEL_ACCESS_TOKEN="tok",
               SITE_URL="https://shop.example.com", STAFF_2FA_REQUIRED=False, SECURE_SSL_REDIRECT=False)
GROUP_ID = "C" + "a" * 32
ORDER_FIELDS = dict(
    payment_method="promptpay", full_name="ธัชพรรณ กาล้อม", phone="084-577-8707", email="secret@example.com",
    address_line="99/1 ซอยลับ", subdistrict="คลองท่อมเหนือ", district="คลองท่อม", province="กระบี่", postcode="81120",
)


def sign(body: bytes, secret: str = SECRET) -> str:
    return base64.b64encode(hmac.new(secret.encode(), body, hashlib.sha256).digest()).decode()


def make_order(**kw) -> Order:
    cat = Category.objects.get_or_create(name="สมุนไพร", slug="herbs")[0]
    product = Product.objects.create(category=cat, name="ฟ้าทะลายโจร", slug=f"p-{Product.objects.count()}",
                                     price=Decimal("149"), image="products/a.png")
    order = Order.objects.create(number=f"HB-{Order.objects.count() + 1:04d}", total=Decimal("298"),
                                 subtotal=Decimal("298"), **{**ORDER_FIELDS, **kw})
    OrderItem.objects.create(order=order, product=product, product_name=product.name, unit_price=Decimal("149"),
                             quantity=2, line_total=Decimal("298"))
    return order


def approved_group(**kw) -> LineGroup:
    return LineGroup.objects.create(group_id=kw.pop("group_id", GROUP_ID), name="ทีมขาย", status=LineGroup.Status.APPROVED,
                                    events=kw.pop("events", list(events.SUBSCRIBABLE)), **kw)


def fake_response(status=200, payload=None):
    resp = mock.Mock(status_code=status, reason="x", content=b"{}" if payload is None else json.dumps(payload).encode())
    resp.json.return_value = payload or {}
    resp.text = json.dumps(payload or {})
    return resp


@override_settings(**LINE_ON)
class WebhookTests(TestCase):
    url = reverse("notifications:line_webhook")

    def post(self, events_list, signature=None):
        body = json.dumps({"events": events_list}).encode()
        return self.client.post(self.url, body, content_type="application/json",
                                HTTP_X_LINE_SIGNATURE=signature if signature is not None else sign(body))

    def join(self, group_id=GROUP_ID):
        return {"type": "join", "replyToken": "rt", "source": {"type": "group", "groupId": group_id}}

    @mock.patch("apps.notifications.tasks.join_followup_task.delay")
    def test_join_creates_pending_group(self, followup):
        with self.captureOnCommitCallbacks(execute=True):
            resp = self.post([self.join()])
        self.assertEqual(resp.status_code, 200)
        group = LineGroup.objects.get(group_id=GROUP_ID)
        self.assertEqual(group.status, LineGroup.Status.PENDING)
        followup.assert_called_once_with(group.pk, "rt")

    def test_bad_signature_rejected(self):
        resp = self.post([self.join()], signature=sign(b"other"))
        self.assertEqual(resp.status_code, 403)
        self.assertFalse(LineGroup.objects.exists())

    @override_settings(LINE_BOT_CHANNEL_SECRET="", LINE_BOT_CHANNEL_ACCESS_TOKEN="")
    def test_not_configured_returns_404(self):
        self.assertEqual(self.client.post(self.url, b"{}", content_type="application/json").status_code, 404)

    def test_verify_request_with_no_events_is_ok(self):
        self.assertEqual(self.post([]).status_code, 200)

    def test_leave_marks_group_left(self):
        approved_group()
        self.post([{"type": "leave", "source": {"type": "group", "groupId": GROUP_ID}}])
        self.assertEqual(LineGroup.objects.get().status, LineGroup.Status.LEFT)

    @mock.patch("apps.notifications.tasks.join_followup_task.delay")
    def test_rejoin_keeps_approved_but_left_or_rejected_needs_approval_again(self, _):
        group = approved_group()
        self.post([self.join()])
        group.refresh_from_db()
        self.assertEqual(group.status, LineGroup.Status.APPROVED)
        for status in (LineGroup.Status.LEFT, LineGroup.Status.REJECTED):
            LineGroup.objects.filter(pk=group.pk).update(status=status)
            self.post([self.join()])
            group.refresh_from_db()
            self.assertEqual(group.status, LineGroup.Status.PENDING)

    @mock.patch("apps.notifications.tasks.join_followup_task.delay")
    def test_message_in_unknown_group_registers_it_once(self, followup):
        msg = {"type": "message", "replyToken": "rt", "source": {"type": "group", "groupId": GROUP_ID},
               "message": {"type": "text", "text": "hi"}}
        with self.captureOnCommitCallbacks(execute=True):
            self.post([msg])
            self.post([msg])
        self.assertEqual(LineGroup.objects.get().status, LineGroup.Status.PENDING)
        followup.assert_called_once_with(LineGroup.objects.get().pk, "")  # ไม่ตอบในกลุ่ม

    def test_ignores_one_to_one_chats(self):
        self.post([{"type": "follow", "source": {"type": "user", "userId": "U1"}}])
        self.assertFalse(LineGroup.objects.exists())


@override_settings(**LINE_ON)
class DispatchTests(TestCase):
    def test_only_approved_groups_that_want_the_event_receive_it(self):
        order = make_order()
        wanted = approved_group(events=[events.ORDER_CREATED])
        approved_group(group_id="C" + "b" * 32, events=[events.LOW_STOCK])
        LineGroup.objects.create(group_id="C" + "c" * 32, status=LineGroup.Status.PENDING, events=list(events.SUBSCRIBABLE))
        LineGroup.objects.create(group_id="C" + "d" * 32, status=LineGroup.Status.REJECTED, events=list(events.SUBSCRIBABLE))
        ids = notify_service.dispatch_event(events.ORDER_CREATED, order.pk)
        self.assertEqual(list(LineNotification.objects.filter(pk__in=ids).values_list("group_id", flat=True)), [wanted.pk])
        self.assertEqual(LineNotification.objects.get().reference, order.number)

    def test_no_groups_no_queries_for_order(self):
        order = make_order()
        with self.assertNumQueries(1):  # ดึงรายชื่อกลุ่มอย่างเดียว ไม่ต้องดึงคำสั่งซื้อ
            self.assertEqual(notify_service.dispatch_event(events.ORDER_CREATED, order.pk), [])

    def test_default_card_hides_personal_data(self):
        order = make_order()
        approved_group()
        notify_service.dispatch_event(events.ORDER_CREATED, order.pk)
        text = json.dumps(LineNotification.objects.get().message, ensure_ascii=False)
        self.assertIn("ธัชพรรณ ก.", text)
        self.assertIn("084-xxx-8707", text)
        self.assertIn("กระบี่", text)
        for secret in ("กาล้อม", "0845778707", "084-577-8707", "secret@example.com", "ซอยลับ"):
            self.assertNotIn(secret, text)

    def test_full_card_for_staff_only_group(self):
        order = make_order()
        approved_group(show_full_customer=True)
        notify_service.dispatch_event(events.ORDER_CREATED, order.pk)
        text = json.dumps(LineNotification.objects.get().message, ensure_ascii=False)
        self.assertIn("ธัชพรรณ กาล้อม", text)
        self.assertIn("084-577-8707", text)
        self.assertIn("ซอยลับ", text)
        self.assertNotIn("secret@example.com", text)

    def test_card_has_https_image_and_dashboard_button(self):
        order = make_order()
        msg = mb.order_created(notify_selector.get_order(order.pk), show_full=False)
        bubble = msg["contents"]
        self.assertEqual(bubble["hero"]["url"], "https://shop.example.com/media/products/a.png")
        self.assertEqual(bubble["footer"]["contents"][0]["action"]["uri"],
                         f"https://shop.example.com{reverse('dashboard:order_detail', args=[order.pk])}")
        self.assertIn(order.number, msg["altText"])

    @override_settings(SITE_URL="http://localhost:8000")
    def test_no_image_when_site_is_not_https(self):
        order = make_order()
        self.assertNotIn("hero", mb.order_created(notify_selector.get_order(order.pk), show_full=False)["contents"])

    def test_daily_summary_labels_fit_and_wrap(self):
        rows = mb.daily_summary(notify_selector.daily_summary())["contents"]["body"]["contents"]
        label, value = rows[0]["contents"]
        self.assertEqual((label["flex"], value["flex"]), (6, 4))
        self.assertTrue(all(r["contents"][0]["wrap"] for r in rows))

    def test_cod_card_is_orange_and_says_cod(self):
        order = make_order(payment_method="cod")
        msg = mb.order_created(notify_selector.get_order(order.pk), show_full=False)
        self.assertEqual(msg["contents"]["header"]["backgroundColor"], mb.ORANGE)
        self.assertIn("เก็บเงินปลายทาง", msg["altText"])

    def test_daily_summary_counts_today(self):
        make_order()
        paid = make_order()
        Order.objects.filter(pk=paid.pk).update(status=Order.Status.PAID, paid_at=timezone.now())
        make_order(payment_method="cod")
        data = notify_selector.daily_summary()
        self.assertEqual((data["orders"], data["paid_count"], data["pending"], data["cod_open"]), (3, 1, 1, 1))
        self.assertEqual(data["paid_total"], Decimal("298"))

    @override_settings(LINE_BOT_ENABLED=False)
    def test_notify_does_nothing_when_disabled(self):
        with mock.patch("apps.notifications.tasks.dispatch_event_task.delay") as delay:
            with self.captureOnCommitCallbacks(execute=True):
                notify_service.notify(events.ORDER_CREATED, 1)
        delay.assert_not_called()


@override_settings(**LINE_ON)
class DeliverTests(TestCase):
    def setUp(self):
        self.group = approved_group()
        self.n = notify_service.queue_test(self.group)

    @mock.patch("apps.notifications.services.line_api.requests.request")
    def test_sent_with_retry_key(self, req):
        req.return_value = fake_response()
        self.assertEqual(notify_service.deliver(self.n.pk), "sent")
        _, kwargs = req.call_args
        self.assertEqual(kwargs["json"]["to"], GROUP_ID)
        self.assertEqual(kwargs["headers"]["X-Line-Retry-Key"], str(self.n.retry_key))
        self.n.refresh_from_db()
        self.assertEqual(self.n.status, LineNotification.Status.SENT)

    @mock.patch("apps.notifications.services.line_api.requests.request")
    def test_conflict_on_retry_key_counts_as_sent(self, req):
        req.return_value = fake_response(409, {"message": "The retry key is already accepted"})
        self.assertEqual(notify_service.deliver(self.n.pk), "sent")

    @mock.patch("apps.notifications.services.line_api.requests.request")
    def test_server_error_retries_then_fails(self, req):
        req.return_value = fake_response(500, {"message": "down"})
        self.assertEqual(notify_service.deliver(self.n.pk, final_attempt=False), "retry")
        self.assertEqual(notify_service.deliver(self.n.pk, final_attempt=True), "failed")
        self.n.refresh_from_db()
        self.assertEqual(self.n.attempts, 2)

    @mock.patch("apps.notifications.services.line_api.requests.request")
    def test_quota_exceeded_is_not_retried(self, req):
        req.return_value = fake_response(429, {"message": "You have reached your monthly limit."})
        self.assertEqual(notify_service.deliver(self.n.pk, final_attempt=False), "failed")
        self.n.refresh_from_db()
        self.assertIn("โควตา", self.n.error)

    @mock.patch("apps.notifications.services.line_api.requests.request")
    def test_group_no_longer_approved_is_not_sent(self, req):
        LineGroup.objects.filter(pk=self.group.pk).update(status=LineGroup.Status.REJECTED)
        self.assertEqual(notify_service.deliver(self.n.pk), "failed")
        req.assert_not_called()

    def test_requeue_only_failed(self):
        self.assertFalse(notify_service.requeue(self.n.pk))
        LineNotification.objects.filter(pk=self.n.pk).update(status=LineNotification.Status.FAILED)
        with mock.patch("apps.notifications.tasks.push_notification_task.delay") as delay:
            with self.captureOnCommitCallbacks(execute=True):
                self.assertTrue(notify_service.requeue(self.n.pk))
        delay.assert_called_once_with(self.n.pk)


class HelperTests(TestCase):
    def test_mask_and_short_name(self):
        self.assertEqual(mb.mask_phone("084-577-8707"), "084-xxx-8707")
        self.assertEqual(mb.mask_phone("12"), "xxx")
        self.assertEqual(mb.short_name("ธัชพรรณ กาล้อม"), "ธัชพรรณ ก.")
        self.assertEqual(mb.short_name("ธัชพรรณ"), "ธัชพรรณ")

    @override_settings(LINE_BOT_CHANNEL_SECRET=SECRET)
    def test_signature(self):
        self.assertTrue(line_api.verify_signature(b"abc", sign(b"abc")))
        self.assertFalse(line_api.verify_signature(b"abc", sign(b"abd")))
        self.assertFalse(line_api.verify_signature(b"abc", ""))


@override_settings(**LINE_ON)
class HookTests(TestCase):
    """เหตุการณ์จริงในระบบเรียก notify หลัง commit"""

    def test_mark_paid_notifies(self):
        from apps.orders.services import order_service

        order = make_order()
        with mock.patch("apps.notifications.tasks.dispatch_event_task.delay") as delay, \
             mock.patch("apps.orders.tasks.send_order_paid_email_task.delay"):
            with self.captureOnCommitCallbacks(execute=True):
                self.assertTrue(order_service.mark_paid(order.pk))
        delay.assert_called_once_with(events.ORDER_PAID, order.pk)

    def test_privacy_request_notifies(self):
        from apps.privacy.services import privacy_service

        user = User.objects.create_user("m1", password="x")
        with mock.patch("apps.notifications.tasks.dispatch_event_task.delay") as delay:
            with self.captureOnCommitCallbacks(execute=True):
                req = privacy_service.submit_request(user, kind="access")
        delay.assert_called_once_with(events.PRIVACY_REQUEST, req.pk)


@override_settings(**LINE_ON)
class DashboardTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("admin1", password="x", is_staff=True)
        self.admin.groups.add(Group.objects.get(name="ผู้ดูแลระบบ"))
        self.group = LineGroup.objects.create(group_id=GROUP_ID, name="ทีมขาย")

    @mock.patch("apps.notifications.tasks.refresh_quota_task.delay")
    def test_admin_sees_page(self, _):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("dashboard:line"))
        self.assertContains(resp, "ทีมขาย")
        self.assertContains(resp, "อนุมัติและเริ่มส่ง")
        self.assertContains(resp, "https://shop.example.com/line/webhook/")

    def test_sales_role_cannot_open(self):
        sales = User.objects.create_user("sales1", password="x", is_staff=True)
        sales.groups.add(Group.objects.get(name="ฝ่ายขาย"))
        self.client.force_login(sales)
        self.assertEqual(self.client.get(reverse("dashboard:line")).status_code, 403)

    def test_approve_with_selected_events(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("dashboard:line_group_save", args=[self.group.pk]),
                         {"events": [events.ORDER_CREATED, "bogus"], "show_full": "1"})
        self.group.refresh_from_db()
        self.assertEqual(self.group.status, LineGroup.Status.APPROVED)
        self.assertEqual(self.group.events, [events.ORDER_CREATED])
        self.assertTrue(self.group.show_full_customer)
        self.assertEqual(self.group.approved_by, self.admin)

    def test_reject_makes_bot_leave(self):
        self.client.force_login(self.admin)
        with mock.patch("apps.notifications.tasks.leave_group_task.delay") as leave:
            with self.captureOnCommitCallbacks(execute=True):
                self.client.post(reverse("dashboard:line_group_reject", args=[self.group.pk]))
        self.group.refresh_from_db()
        self.assertEqual(self.group.status, LineGroup.Status.REJECTED)
        leave.assert_called_once_with(GROUP_ID)

    def test_test_button_queues_for_approved_group(self):
        group_service.approve(self.group, by=self.admin)
        self.client.force_login(self.admin)
        with mock.patch("apps.notifications.tasks.push_notification_task.delay") as delay:
            self.client.post(reverse("dashboard:line_group_test", args=[self.group.pk]))
        n = LineNotification.objects.get(event=events.TEST)
        delay.assert_called_once_with(n.pk)
