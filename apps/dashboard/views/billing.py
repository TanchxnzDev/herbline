from django.contrib import messages
from django.forms.models import model_to_dict
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from apps.billing import selectors as billing_selectors
from apps.billing import views as billing_views
from apps.billing.models import TaxDocument
from apps.billing.services import document_service
from apps.core.decorators import staff_required
from apps.core.services import audit_service

from ..forms import CompanyProfileForm, TaxInvoiceForm
from .helpers import paginate


@staff_required("billing.view_taxdocument")
def document_list(request):
    q = request.GET.get("q", "").strip()
    doc_type = request.GET.get("type", "")
    return render(request, "dashboard/billing/list.html", {
        "page_obj": paginate(request, billing_selectors.list_documents(q=q, doc_type=doc_type)),
        "q": q, "doc_type": doc_type, "types": TaxDocument.Type.choices,
    })


def _doc(pk: int) -> TaxDocument:
    doc = billing_selectors.get_document(pk=pk)
    if doc is None:
        raise Http404
    return doc


@require_GET
@staff_required("billing.view_taxdocument")
def document_detail(request, pk: int):
    doc = _doc(pk)
    return billing_views.document_response(
        request, doc, back_url=reverse("dashboard:order_detail", args=[doc.order_id]),
        pdf_url=reverse("dashboard:document_pdf", args=[pk]),
    )


@require_GET
@staff_required("billing.view_taxdocument")
def document_pdf(request, pk: int):
    return billing_views.pdf_response(_doc(pk), fallback_url=reverse("dashboard:document_detail", args=[pk]))


@require_POST
@staff_required("billing.add_taxdocument")
def issue_receipt(request, order_id: int):
    """สำหรับคำสั่งซื้อที่ชำระก่อนมีระบบใบเสร็จ (ปกติระบบออกให้อัตโนมัติตอนชำระเงิน)"""
    try:
        doc = document_service.issue_receipt(order_id, user=request.user)
        audit_service.log(request.user, "billing.issue", doc, {"number": doc.number})
        messages.success(request, f"ออกใบเสร็จ {doc.number} แล้ว")
    except document_service.DocumentError as exc:
        messages.error(request, str(exc))
    return redirect("dashboard:order_detail", pk=order_id)


@require_POST
@staff_required("billing.add_taxdocument")
def issue_tax_invoice(request, order_id: int):
    form = TaxInvoiceForm(request.POST)
    if not form.is_valid():
        messages.error(request, "กรุณากรอกข้อมูลผู้ซื้อให้ครบ")
        return redirect("dashboard:order_detail", pk=order_id)
    try:
        doc = document_service.issue_tax_invoice(order_id, user=request.user, **form.cleaned_data)
        audit_service.log(request.user, "billing.issue", doc, {"number": doc.number})
        messages.success(request, f"ออกใบกำกับภาษี {doc.number} แล้ว")
    except document_service.DocumentError as exc:
        messages.error(request, str(exc))
    return redirect("dashboard:order_detail", pk=order_id)


@staff_required("billing.change_companyprofile")
def company_settings(request):
    company = document_service.get_company()
    form = CompanyProfileForm(request.POST or None, initial=model_to_dict(company))
    if request.method == "POST" and form.is_valid():
        changes = audit_service.diff(company, form.cleaned_data)
        company = document_service.update_company(**form.cleaned_data)
        if changes:
            audit_service.log(request.user, "billing.company", company, changes)
        messages.success(request, "บันทึกข้อมูลบริษัทแล้ว เอกสารที่ออกหลังจากนี้จะใช้ข้อมูลใหม่")
        return redirect("dashboard:company_settings")
    return render(request, "dashboard/billing/company.html", {"form": form, "company": company})
