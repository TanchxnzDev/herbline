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


def _send(template: str, order, subject: str) -> None:
    context = {"order": order, "items": order.items.all(), "site_url": settings.SITE_URL, "SITE_NAME": settings.SITE_NAME}
    text = render_to_string(f"orders/emails/{template}.txt", context)
    html = render_to_string(f"orders/emails/{template}.html", context)
    msg = EmailMultiAlternatives(subject, text, settings.DEFAULT_FROM_EMAIL, [order.email])
    msg.attach_alternative(html, "text/html")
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


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_order_paid_email_task(self, order_id: int) -> None:
    from apps.orders.selectors.order_selector import get_order_for_email

    order = get_order_for_email(order_id)
    if order:
        try:
            _send("order_paid", order, f"ชำระเงินคำสั่งซื้อ {order.number} สำเร็จ")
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
