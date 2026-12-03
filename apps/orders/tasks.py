"""งานเบื้องหลังของคำสั่งซื้อ: เรียก payment gateway และส่งอีเมล"""
import logging

from celery import shared_task
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

from apps.orders.payments.base import PaymentGatewayError

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3, default_retry_delay=5)
def create_charge_task(self, payment_id: int, card_token: str = "") -> None:
    from apps.orders.services import payment_service

    payment_service.create_charge(payment_id, card_token)


@shared_task(bind=True, max_retries=5, default_retry_delay=10)
def refresh_payment_task(self, charge_id: str) -> None:
    from apps.orders.services import payment_service

    try:
        payment_service.refresh_payment(charge_id)
    except PaymentGatewayError as exc:
        raise self.retry(exc=exc) from exc


def _send(template: str, order, subject: str, *, extra: dict | None = None,
          attachments: list[tuple[str, bytes, str]] | None = None) -> None:
    context = {"order": order, "items": order.items.all(), "site_url": settings.SITE_URL,
               "SITE_NAME": settings.SITE_NAME, **(extra or {})}
    text = render_to_string(f"orders/emails/{template}.txt", context)
    html = render_to_string(f"orders/emails/{template}.html", context)
    msg = EmailMultiAlternatives(subject, text, settings.DEFAULT_FROM_EMAIL, [order.email])
    msg.attach_alternative(html, "text/html")
    for name, content, mimetype in attachments or []:
        msg.attach(name, content, mimetype)
    msg.send()


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_order_created_email_task(self, order_id: int) -> None:
    from apps.orders.selectors.order_selector import get_order_for_email

    order = get_order_for_email(order_id)
    if order:
        try:
            _send("order_created", order, f"ได้รับคำสั่งซื้อ {order.number} แล้ว")
        except OSError as exc:
            raise self.retry(exc=exc) from exc


def _receipt_parts(order) -> dict:
    """ลิงก์ใบเสร็จ + ไฟล์ PDF แนบ (ถ้าเครื่องนี้สร้าง PDF ได้ ไม่งั้นส่งแค่ลิงก์)"""
    from django.urls import reverse

    from apps.billing.services import pdf_service
    from apps.billing.views import email_token

    doc = order.tax_documents.order_by("id").first()
    if doc is None:
        return {}
    url = (settings.SITE_URL.rstrip("/") + reverse("billing:document", args=[order.public_id, doc.number])
           + f"?t={email_token(doc)}")
    pdf = pdf_service.render_pdf(doc)
    return {
        "extra": {"receipt": doc, "receipt_url": url},
        "attachments": [(pdf_service.filename(doc), pdf, "application/pdf")] if pdf else [],
    }


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_order_paid_email_task(self, order_id: int) -> None:
    from apps.orders.selectors.order_selector import get_order_for_email

    order = get_order_for_email(order_id)
    if order:
        try:
            _send("order_paid", order, f"ชำระเงินคำสั่งซื้อ {order.number} สำเร็จ", **_receipt_parts(order))
        except OSError as exc:
            raise self.retry(exc=exc) from exc


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_order_shipped_email_task(self, order_id: int) -> None:
    from apps.orders.selectors.order_selector import get_order_for_email

    order = get_order_for_email(order_id)
    if order:
        try:
            _send("order_shipped", order, f"จัดส่งคำสั่งซื้อ {order.number} แล้ว")
        except OSError as exc:
            raise self.retry(exc=exc) from exc


@shared_task
def recheck_payments_task() -> int:
    from apps.orders.services import payment_service

    return payment_service.recheck_payments()


@shared_task
def cancel_unpaid_orders_task() -> int:
    from apps.orders.services import payment_service

    return payment_service.cancel_unpaid_orders()
