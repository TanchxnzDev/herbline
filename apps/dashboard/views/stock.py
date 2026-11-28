"""สต็อก: ประวัติความเคลื่อนไหว, รับสินค้าเข้า, ปรับยอดจากหน้าสินค้า"""
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.catalog.models import Product, StockMovement
from apps.catalog.selectors import stock_selector
from apps.catalog.services import stock_service
from apps.core.decorators import staff_required

from ..forms import StockAdjustForm, StockReceiveForm, StockReceiveFormSet
from .helpers import paginate

R = StockMovement.Reason


@staff_required("catalog.view_stockmovement")
def stock_history(request):
    q = request.GET.get("q", "").strip()
    reason = request.GET.get("reason", "")
    try:
        product_id = int(request.GET.get("product") or 0) or None
    except ValueError:
        product_id = None
    product = Product.objects.only("id", "name", "stock").filter(pk=product_id).first() if product_id else None
    return render(request, "dashboard/stock/history.html", {
        "page_obj": paginate(request, stock_selector.movements(product_id=product_id, reason=reason, q=q), 50),
        "q": q, "reason": reason, "reasons": R.choices, "product": product,
        "low_stock": stock_selector.low_stock(),
    })


@staff_required("catalog.add_stockmovement")
def stock_receive(request):
    choices = stock_selector.tracked_product_choices()
    form = StockReceiveForm(request.POST or None)
    formset = StockReceiveFormSet(request.POST or None, form_kwargs={"product_choices": choices}, prefix="row")
    if request.method == "POST" and form.is_valid() and formset.is_valid():
        # รวมสินค้าซ้ำในใบเดียว (พิมพ์ซ้ำ 2 แถว = รับเข้ารวมกัน)
        lines: dict[int, int] = {}
        for row in formset.cleaned_data:
            if row.get("product"):
                lines[row["product"]] = lines.get(row["product"], 0) + row["quantity"]
        if not lines:
            messages.error(request, "ยังไม่ได้ใส่สินค้า")
        else:
            try:
                n = stock_service.receive(list(lines.items()), user=request.user,
                                          reference=form.cleaned_data["reference"], note=form.cleaned_data["note"])
            except stock_service.StockError as exc:
                messages.error(request, str(exc))
            else:
                messages.success(request, f"รับสินค้าเข้า {n} รายการแล้ว")
                return redirect(f"{reverse('dashboard:stock')}?reason={R.RECEIVE}")
    return render(request, "dashboard/stock/receive.html", {
        "form": form, "formset": formset, "has_products": bool(choices),
    })


@require_POST
@staff_required("catalog.add_stockmovement")
def stock_adjust(request, pk: int):
    product = get_object_or_404(Product.objects.only("id", "name", "track_stock"), pk=pk)
    form = StockAdjustForm(request.POST)
    if not form.is_valid():
        errors = [e for errs in form.errors.values() for e in errs]
        messages.error(request, " ".join(errors))
        return redirect("dashboard:product_edit", pk=pk)
    mode, qty = form.cleaned_data["mode"], form.cleaned_data["quantity"]
    ref, note = form.cleaned_data["reference"], form.cleaned_data["note"].strip()
    try:
        if mode == "receive":
            new = stock_service.move(pk, qty, reason=R.RECEIVE, user=request.user, reference=ref, note=note)
        elif mode == "write_off":
            new = stock_service.move(pk, -qty, reason=R.WRITE_OFF, user=request.user, reference=ref, note=note)
        else:
            new = stock_service.set_count(pk, qty, user=request.user, note=note)
    except stock_service.StockError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f"{product.name} คงเหลือ {new}")
    return redirect("dashboard:product_edit", pk=pk)
