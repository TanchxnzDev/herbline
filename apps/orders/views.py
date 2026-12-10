import json
import logging

from django.conf import settings
from django.contrib import messages
from django.http import Http404, HttpResponse, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from apps.billing import selectors as billing_selectors
from apps.core.selectors import address_selector
from apps.members.selectors import member_selector
from apps.members.services import referral_service

from .access import MY_ORDERS_KEY, can_view_order
from .forms import CheckoutForm
from .models import Order
from .payments.base import PaymentGatewayError
from .selectors import order_selector
from .services import cart_service, order_service, payment_service
from .tasks import refresh_payment_task, send_order_created_email_task

logger = logging.getLogger(__name__)



def _get_order_or_404(request, public_id) -> Order:
    order = order_selector.get_order_by_public_id(public_id)
    if order is None or not can_view_order(request, order):
        raise Http404
    return order


# ---------------------------------------------------------------------------
# ตะกร้า
# ---------------------------------------------------------------------------
def cart_detail(request):
    summary = cart_service.summarize(
        cart_service.get_cart(request), member_pricing=member_selector.is_active_member(request.user)
    )
    template = "orders/partials/cart_body.html" if request.htmx else "orders/cart.html"
    return render(request, template, {"summary": summary})


@require_GET
def cart_mini(request):
    """ตะกร้าย่อในแถบด้านขวาของหน้าร้าน (HTMX โหลดตอนเปิดแถบ)"""
    summary = cart_service.summarize(
        cart_service.get_cart(request), member_pricing=member_selector.is_active_member(request.user)
    )
    return render(request, "orders/partials/cart_mini.html", {"summary": summary})


@require_POST
def cart_add(request):
    try:
        count = cart_service.add_item(request, int(request.POST["product_id"]), int(request.POST.get("quantity", 1)))
    except (KeyError, ValueError):
        return HttpResponseBadRequest()
    except cart_service.CartError as exc:
        if request.htmx:
            return render(request, "orders/partials/cart_toast.html", {"error": str(exc)})
        messages.error(request, str(exc))
        return redirect(request.META.get("HTTP_REFERER") or "orders:cart")
    if request.htmx:
        return render(request, "orders/partials/cart_toast.html", {"cart_count": count})
    messages.success(request, "เพิ่มสินค้าลงตะกร้าแล้ว")
    return redirect("orders:cart")


@require_POST
def cart_update(request, item_id: int):
    try:
        quantity = int(request.POST.get("quantity", 0))
    except ValueError:
        return HttpResponseBadRequest()
    cart_service.update_item(request, item_id, quantity)
    return cart_detail(request) if request.htmx else redirect("orders:cart")


# ---------------------------------------------------------------------------
# สั่งซื้อ
# ---------------------------------------------------------------------------
def checkout(request):
    cart = cart_service.get_cart(request)
    member = member_selector.get_member(request.user)
    member_pricing = bool(member and member.is_active_member)
    summary = cart_service.summarize(cart, member_pricing=member_pricing)
    if summary.is_empty:
        return redirect("orders:cart")

    # สมาชิก: เติมชื่อ/เบอร์/อีเมลให้ก่อน
    initial = {}
    if member:
        initial = {"full_name": member.user.get_full_name(), "phone": member.phone, "email": member.user.email}
    form = CheckoutForm(request.POST or None, initial=initial, card_enabled=settings.PAYMENT_CARD_ENABLED,
                        cod_enabled=settings.COD_ENABLED)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        shipping = order_service.ShippingInfo(**{
            k: data[k] for k in (
                "full_name", "phone", "email", "address_line", "subdistrict", "district", "province", "postcode", "note"
            )
        })
        try:
            order = order_service.create_order_from_cart(
                cart, shipping=shipping, payment_method=data["payment_method"], user=request.user,
                referrer_code=_referrer_code(member, request), member_pricing=member_pricing,
            )
        except order_service.CheckoutError as exc:
            messages.error(request, str(exc))
            return redirect("orders:cart")
        request.session[cart_service.CART_COUNT_KEY] = 0
        request.session[MY_ORDERS_KEY] = [*request.session.get(MY_ORDERS_KEY, [])[-19:], str(order.public_id)]
        send_order_created_email_task.delay(order.pk)
        if not order.is_cod:
            payment_service.start_payment(order)
        return redirect(order.get_absolute_url())

    cod_fee = cart_service.shipping_fee_for(summary.subtotal, Order.PaymentMethod.COD)
    return render(request, "orders/checkout.html", {
        "form": form,
        "summary": summary,
        "cod": {"fee": cod_fee, "total": summary.subtotal + cod_fee},
        "has_address_data": address_selector.has_address_data(),
        "provinces": address_selector.list_provinces(),
        "address": _selected_address(request),
    })


def _referrer_code(member, request) -> str:
    """สมาชิกซื้อเอง -> ผู้แนะนำคือ sponsor ของตัวเอง, ลูกค้าทั่วไป -> รหัสจากลิงก์ Affiliate"""
    if member is not None:
        return member.sponsor.code if member.sponsor_id else ""
    return referral_service.current_ref(request)


def _selected_address(request) -> dict:
    """ฟอร์มไม่ผ่าน -> ให้ dropdown ที่อยู่คงค่าที่ลูกค้าเลือกไว้"""
    try:
        sub_id = int(request.POST.get("subdistrict_id") or 0)
    except ValueError:
        sub_id = 0
    sub = address_selector.resolve_subdistrict(sub_id) if sub_id else None
    if sub is None:
        return {}
    return {
        "province_id": sub.district.province_id,
        "district_id": sub.district_id,
        "subdistrict_id": sub.pk,
        "districts": address_selector.list_districts(sub.district.province_id),
        "subdistricts": address_selector.list_subdistricts(sub.district_id),
    }


def order_detail(request, public_id):
    order = _get_order_or_404(request, public_id)
    payment = next(iter(order.payments.all()), None)
    if request.GET.get("returned") and payment and payment.charge_id:
        # กลับมาจากหน้าธนาคาร (3-D Secure): ตรวจสถานะล่าสุดเบื้องหลัง
        refresh_payment_task.delay(payment.charge_id)
    return render(request, "orders/order_detail.html", {
        "order": order, "payment": payment, "is_mock": payment and payment.gateway == "mock",
        "documents": billing_selectors.documents_for_order(order.pk),
    })


@require_POST
def order_pay(request, public_id):
    """สร้าง QR ใหม่ (เช่น QR เดิมหมดอายุ)"""
    order = _get_order_or_404(request, public_id)
    try:
        payment_service.start_payment(order)
    except PaymentGatewayError as exc:
        messages.error(request, str(exc))
    return redirect(order.get_absolute_url())


@require_GET
def payment_status(request, public_id):
    """HTMX poll ทุก 3 วินาที: ส่งกล่องสถานะการชำระเงินกลับไป"""
    order = _get_order_or_404(request, public_id)
    payment = order_selector.get_latest_payment(order.pk)
    response = render(request, "orders/partials/payment_box.html", {
        "order": order, "payment": payment, "is_mock": payment and payment.gateway == "mock",
    })
    if order.status != Order.Status.PENDING_PAYMENT:
        response["HX-Refresh"] = "true"  # จ่ายแล้ว -> โหลดหน้าใหม่ให้เห็นสถานะ
    return response


@require_POST
def simulate_payment(request, public_id):
    if not settings.DEBUG:
        raise Http404
    order = _get_order_or_404(request, public_id)
    payment = order_selector.get_latest_payment(order.pk)
    if payment is None:
        raise Http404
    try:
        payment_service.simulate_success(payment)
    except PermissionError:
        raise Http404 from None
    return redirect(order.get_absolute_url())


@csrf_exempt
@require_POST
def omise_webhook(request):
    """
    Omise ส่ง event มาเมื่อสถานะ charge เปลี่ยน
    ไม่เชื่อข้อมูลใน body: ใช้แค่ charge id แล้วให้ Celery ไปถาม Omise ซ้ำ
    """
    try:
        event = json.loads(request.body)
        data = event.get("data") or {}
        charge_id = data.get("id") if data.get("object") == "charge" else None
    except (ValueError, AttributeError):
        return HttpResponseBadRequest()
    if charge_id and str(charge_id).startswith("chrg_"):
        refresh_payment_task.delay(charge_id)
    return HttpResponse(status=204)


# ---------------------------------------------------------------------------
# ที่อยู่ (HTMX dropdown)
# ---------------------------------------------------------------------------
@require_GET
def address_options(request, level: str):
    try:
        # select ที่ trigger ส่งค่าตัวเองมา (province_id หรือ district_id)
        parent = int(request.GET.get("province_id") or request.GET.get("district_id") or 0)
    except ValueError:
        parent = 0
    if level == "districts":
        options = address_selector.list_districts(parent) if parent else []
    elif level == "subdistricts":
        options = address_selector.list_subdistricts(parent) if parent else []
    else:
        raise Http404
    return render(request, "orders/partials/address_options.html", {"options": options, "level": level})
