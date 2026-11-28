from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from apps.billing import selectors as billing_selectors
from apps.billing.services import document_service
from apps.core.decorators import staff_required
from apps.core.services import audit_service
from apps.orders.models import Order
from apps.orders.services import order_admin_service

from ..forms import OrderStatusForm, OrderTrackingForm, TaxInvoiceForm
from ..selectors import list_selector
from .helpers import paginate, parse_date, selected_ids


@staff_required("orders.view_order")
def order_list(request):
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    qs = list_selector.orders(
        q=q, status=status,
        date_from=parse_date(request.GET.get("from")), date_to=parse_date(request.GET.get("to")),
    )
    context = {
        "page_obj": paginate(request, qs),
        "q": q, "status": status,
        "statuses": Order.Status.choices,
        "counts": list_selector.order_status_counts(),
    }
    template = "dashboard/orders/_table.html" if request.htmx and not request.htmx.boosted else "dashboard/orders/list.html"
    return render(request, template, context)


@staff_required("orders.view_order")
def order_detail(request, pk: int):
    order = list_selector.order_detail(pk)
    if order is None:
        raise Http404
    return render(request, "dashboard/orders/detail.html", {
        "order": order,
        "next_statuses": order_admin_service.allowed_next(order),
        "tracking_form": OrderTrackingForm(initial={
            "carrier": order.carrier or OrderTrackingForm.CARRIERS[0], "tracking_number": order.tracking_number,
        }),
        "history": audit_service.history_for(order),
        "member": getattr(order.user, "member", None) if order.user_id else None,
        "documents": billing_selectors.documents_for_order(order.pk),
        "company": document_service.get_company(),
        "tax_invoice_form": TaxInvoiceForm(initial={"name": order.full_name, "address": order.full_address}),
    })


@require_POST
@staff_required("orders.change_order")
def order_status(request, pk: int):
    form = OrderStatusForm(request.POST)
    if form.is_valid():
        try:
            order_admin_service.change_status(pk, form.cleaned_data["status"], user=request.user, note=form.cleaned_data["note"])
            messages.success(request, "เปลี่ยนสถานะแล้ว")
        except order_admin_service.OrderActionError as exc:
            messages.error(request, str(exc))
    return redirect("dashboard:order_detail", pk=pk)


@require_POST
@staff_required("orders.change_order")
def order_tracking(request, pk: int):
    form = OrderTrackingForm(request.POST)
    if form.is_valid():
        try:
            order_admin_service.set_tracking(
                pk, carrier=form.cleaned_data["carrier"], tracking_number=form.cleaned_data["tracking_number"],
                user=request.user, notify=form.cleaned_data["notify"],
            )
            messages.success(request, "บันทึกเลขพัสดุแล้ว")
        except order_admin_service.OrderActionError as exc:
            messages.error(request, str(exc))
    else:
        messages.error(request, "กรุณากรอกเลขพัสดุ")
    return redirect("dashboard:order_detail", pk=pk)


@require_POST
@staff_required("orders.change_order")
def order_bulk(request):
    ids = selected_ids(request)
    action = request.POST.get("action", "")
    if not ids:
        messages.error(request, "ยังไม่ได้เลือกคำสั่งซื้อ")
    elif action == "print":
        return order_print(request, ids)
    elif action in Order.Status.values:
        done, errors = order_admin_service.bulk_change_status(ids, action, user=request.user)
        if done:
            messages.success(request, f"เปลี่ยนสถานะ {done} รายการ")
        for err in errors[:5]:
            messages.error(request, err)
    return redirect(request.POST.get("next") or "dashboard:orders")


@staff_required("orders.view_order")
def order_print_one(request, pk: int):
    return order_print(request, [pk])


def order_print(request, ids: list[int]):
    """ใบปะหน้า + รายการสินค้า สำหรับพิมพ์ (ใช้ปุ่มพิมพ์ของ browser บันทึกเป็น PDF ได้)"""
    return render(request, "dashboard/orders/print.html", {"orders": list_selector.orders_for_print(ids)})
