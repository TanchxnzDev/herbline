"""
หน้าเอกสารของลูกค้า
ดูได้เมื่อ: เป็นเจ้าของคำสั่งซื้อ/พนักงาน/session ที่สั่งซื้อ (กติกาเดียวกับหน้าคำสั่งซื้อ)
หรือเปิดจากลิงก์ในอีเมล ซึ่งมี token ที่เซ็นด้วย SECRET_KEY (เปิดจากเครื่องไหนก็ได้ แต่ปลอมไม่ได้)
ใบเสร็จมีชื่อและที่อยู่ลูกค้า จึงไม่ปล่อยให้แค่รู้ URL ก็เปิดได้
"""
from django.core import signing
from django.http import Http404, HttpResponse
from django.shortcuts import redirect
from django.templatetags.static import static
from django.urls import reverse
from django.views.decorators.http import require_GET

from apps.orders.access import can_view_order

from . import selectors
from .services import pdf_service

_SIGNER = signing.Signer(salt="billing.document")


def email_token(doc) -> str:
    return _SIGNER.signature(f"{doc.order.public_id}:{doc.number}")


def _get(request, public_id, number):
    doc = selectors.get_document(order__public_id=public_id, number=number)
    if doc is None:
        raise Http404
    token = request.GET.get("t", "")
    if not (can_view_order(request, doc.order) or (token and signing.constant_time_compare(token, email_token(doc)))):
        raise Http404  # 404 ไม่ใช่ 403: ไม่บอกว่ามีเอกสารนี้อยู่
    return doc


def _with_token(url: str, request) -> str:
    token = request.GET.get("t")
    return f"{url}?t={token}" if token else url


def document_response(request, doc, *, back_url: str, pdf_url: str) -> HttpResponse:
    html = pdf_service.render_html(
        doc, font_base=static("fonts/"), show_toolbar=True, back_url=back_url,
        pdf_url=pdf_url if pdf_service.is_available() else "",
    )
    resp = HttpResponse(html)
    resp["X-Robots-Tag"] = "noindex"
    return resp


def pdf_response(doc, *, fallback_url: str) -> HttpResponse:
    pdf = pdf_service.render_pdf(doc)
    if pdf is None:
        return redirect(fallback_url)
    resp = HttpResponse(pdf, content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="{pdf_service.filename(doc)}"'
    return resp


@require_GET
def document(request, public_id, number: str):
    doc = _get(request, public_id, number)
    return document_response(
        request, doc, back_url=doc.order.get_absolute_url() if can_view_order(request, doc.order) else "",
        pdf_url=_with_token(reverse("billing:document_pdf", args=[public_id, number]), request),
    )


@require_GET
def document_pdf(request, public_id, number: str):
    doc = _get(request, public_id, number)
    return pdf_response(doc, fallback_url=_with_token(reverse("billing:document", args=[public_id, number]), request))
