from decimal import InvalidOperation

from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.catalog.models import Product, ProductImage
from apps.catalog.selectors import stock_selector
from apps.catalog.services import product_admin_service, stock_service
from apps.core.decorators import staff_required
from apps.core.services import audit_service

from ..forms import ProductForm, StockAdjustForm
from ..selectors import list_selector
from .helpers import paginate, selected_ids


@staff_required("catalog.view_product")
def product_list(request):
    q = request.GET.get("q", "").strip()
    category = request.GET.get("category", "")
    state = request.GET.get("state", "")
    context = {
        "page_obj": paginate(request, list_selector.products(q=q, category=category, state=state), 50),
        "q": q, "category": category, "state": state,
        "categories": list_selector.categories(),
        "bulk_actions": product_admin_service.BULK_ACTIONS,
        "quick_edit": request.GET.get("mode") == "quick",
    }
    template = "dashboard/products/_table.html" if request.htmx else "dashboard/products/list.html"
    return render(request, template, context)


@staff_required("catalog.change_product")
def product_edit(request, pk: int | None = None):
    instance = get_object_or_404(Product, pk=pk) if pk else Product()
    if pk is None and not request.user.has_perm("catalog.add_product"):
        raise Http404
    # เก็บลิงก์หน้าร้านไว้ก่อน: ฟอร์มที่ไม่ผ่านจะเขียนค่าที่กรอก (เช่น slug ว่าง) ลง instance
    storefront_url = instance.get_absolute_url() if instance.pk else ""
    form = ProductForm(request.POST or None, request.FILES or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        data = {k: v for k, v in form.cleaned_data.items()}
        # ไฟล์รูปหลัก: ถ้าไม่ได้อัปโหลดใหม่ ไม่ต้องเขียนทับ
        if not request.FILES.get("image") and data.get("image") is not False:
            data.pop("image", None)
        product = product_admin_service.save_product(
            instance, data, user=request.user, new_images=request.FILES.getlist("gallery"),
        )
        messages.success(request, f"บันทึก {product.name} แล้ว")
        return redirect("dashboard:product_edit", pk=product.pk)
    return render(request, "dashboard/products/edit.html", {
        "form": form,
        "product": instance,
        "storefront_url": storefront_url,
        "images": instance.images.all() if instance.pk else [],
        "history": audit_service.history_for(instance) if instance.pk else [],
        "movements": stock_selector.recent_for_product(instance.pk) if instance.pk and instance.track_stock else [],
        "stock_form": StockAdjustForm() if instance.pk and instance.track_stock else None,
    })


@require_POST
@staff_required("catalog.change_product")
def product_image_delete(request, image_id: int):
    img = get_object_or_404(ProductImage.objects.only("id", "product_id"), pk=image_id)
    product_admin_service.delete_image(image_id, user=request.user)
    return redirect("dashboard:product_edit", pk=img.product_id)


@require_POST
@staff_required("catalog.change_product")
def product_bulk(request):
    ids = selected_ids(request)
    action = request.POST.get("action", "")
    if ids and action in product_admin_service.BULK_ACTIONS:
        n = product_admin_service.bulk_action(ids, action, user=request.user)
        messages.success(request, f"{product_admin_service.BULK_ACTIONS[action][0]} {n} รายการ")
    else:
        messages.error(request, "เลือกสินค้าและคำสั่งก่อน")
    return redirect(request.POST.get("next") or "dashboard:products")


@require_POST
@staff_required("catalog.change_product")
def product_quick_save(request):
    """บันทึกตารางแก้ราคา/ราคาสมาชิก/PV/สต็อก ทีละหลายรายการ"""
    rows: dict[int, dict] = {}
    counts: dict[int, int] = {}
    # ช่องสต็อกในตารางใช้ได้เฉพาะคนที่มีสิทธิ์ปรับสต็อก
    can_count = request.user.has_perm("catalog.add_stockmovement")
    try:
        for pk in selected_ids(request):
            price = product_admin_service.parse_decimal(request.POST.get(f"price_{pk}"))
            if price is None:
                raise InvalidOperation
            rows[pk] = {
                "price": price,
                "member_price": product_admin_service.parse_decimal(request.POST.get(f"member_price_{pk}")),
                "pv": product_admin_service.parse_decimal(request.POST.get(f"pv_{pk}")) or 0,
            }
            raw_stock = request.POST.get(f"stock_{pk}")
            if can_count and raw_stock not in (None, ""):
                counts[pk] = int(raw_stock)
                if counts[pk] < 0:
                    raise ValueError
    except (InvalidOperation, ValueError):
        messages.error(request, "มีช่องที่ไม่ใช่ตัวเลข กรุณาตรวจสอบ")
        return redirect(request.POST.get("next") or "dashboard:products")
    try:
        n = product_admin_service.bulk_update_prices(rows, user=request.user, counts=counts)
    except stock_service.StockError as exc:
        messages.error(request, str(exc))
        return redirect(request.POST.get("next") or "dashboard:products")
    messages.success(request, f"บันทึกการเปลี่ยนแปลง {n} รายการ")
    return redirect(request.POST.get("next") or "dashboard:products")
