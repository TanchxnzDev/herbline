"""
ตะกร้าสินค้า

เก็บ cart_id ไว้ใน session และเก็บจำนวนชิ้นไว้ใน session ด้วย (CART_COUNT_KEY)
เพื่อให้ header แสดงจำนวนในตะกร้าได้ทุกหน้าโดยไม่ต้อง query
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone

from apps.catalog.models import Product
from apps.orders.models import Cart, CartItem, Order

CART_SESSION_KEY = "cart_id"
CART_COUNT_KEY = "cart_count"
MAX_QTY_PER_ITEM = 99


class CartError(Exception):
    pass


def _get_cart(request, *, create: bool) -> Cart | None:
    cart_id = request.session.get(CART_SESSION_KEY)
    cart = Cart.objects.filter(pk=cart_id).first() if cart_id else None
    if cart is None and request.user.is_authenticated:
        cart = Cart.objects.filter(user=request.user).order_by("-updated_at").first()
    if cart is None and create:
        cart = Cart.objects.create(user=request.user if request.user.is_authenticated else None)
    if cart is not None:
        request.session[CART_SESSION_KEY] = cart.pk
    return cart


def _refresh_count(request, cart: Cart | None) -> int:
    count = 0
    if cart is not None:
        count = cart.items.aggregate(n=Sum("quantity"))["n"] or 0
    request.session[CART_COUNT_KEY] = count
    return count


def get_cart(request) -> Cart | None:
    return _get_cart(request, create=False)


@transaction.atomic
def add_item(request, product_id: int, quantity: int = 1) -> int:
    """เพิ่มสินค้า คืนจำนวนชิ้นทั้งหมดในตะกร้า"""
    product = Product.objects.filter(pk=product_id, is_active=True).only("id", "stock", "track_stock").first()
    if product is None:
        raise CartError("ไม่พบสินค้านี้")
    quantity = max(1, min(int(quantity), MAX_QTY_PER_ITEM))
    cart = _get_cart(request, create=True)
    item, created = CartItem.objects.get_or_create(cart=cart, product=product, defaults={"quantity": quantity})
    if not created:
        CartItem.objects.filter(pk=item.pk).update(quantity=F("quantity") + quantity)
        item.refresh_from_db(fields=["quantity"])
    if product.track_stock and item.quantity > product.stock:
        raise CartError(f"สินค้าคงเหลือ {product.stock} ชิ้น")
    if item.quantity > MAX_QTY_PER_ITEM:
        CartItem.objects.filter(pk=item.pk).update(quantity=MAX_QTY_PER_ITEM)
    Cart.objects.filter(pk=cart.pk).update(updated_at=timezone.now())
    return _refresh_count(request, cart)


def update_item(request, item_id: int, quantity: int) -> int:
    cart = get_cart(request)
    if cart is None:
        return 0
    quantity = int(quantity)
    qs = CartItem.objects.filter(pk=item_id, cart=cart)
    if quantity <= 0:
        qs.delete()
    else:
        qs.update(quantity=min(quantity, MAX_QTY_PER_ITEM))
    return _refresh_count(request, cart)


def remove_item(request, item_id: int) -> int:
    return update_item(request, item_id, 0)


def clear(request) -> None:
    cart = get_cart(request)
    if cart is not None:
        cart.items.all().delete()
    _refresh_count(request, None)


# ---------------------------------------------------------------------------
# สรุปยอด
# ---------------------------------------------------------------------------
@dataclass
class CartLine:
    item_id: int
    product: Product
    quantity: int
    unit_price: Decimal
    line_total: Decimal

    @property
    def in_stock(self) -> bool:
        return not self.product.track_stock or self.product.stock >= self.quantity


@dataclass
class CartSummary:
    lines: list[CartLine]
    subtotal: Decimal
    shipping_fee: Decimal
    total: Decimal
    total_pv: Decimal
    count: int

    @property
    def is_empty(self) -> bool:
        return not self.lines

    @property
    def has_stock_problem(self) -> bool:
        return any(not line.in_stock for line in self.lines)


def shipping_fee_for(subtotal: Decimal, payment_method: str = "") -> Decimal:
    """ส่งฟรีเมื่อยอดสินค้าถึง FREE_SHIPPING_MIN ยกเว้นเก็บเงินปลายทาง (ค่าส่งคงที่ COD_SHIPPING_FEE)"""
    if subtotal <= 0:
        return Decimal("0")
    if payment_method == Order.PaymentMethod.COD:
        return Decimal(str(settings.COD_SHIPPING_FEE))
    fee = Decimal(str(settings.SHIPPING_FEE))
    free_min = Decimal(str(settings.FREE_SHIPPING_MIN))
    if free_min > 0 and subtotal >= free_min:
        return Decimal("0")
    return fee


def summarize(cart: Cart | None, *, member_pricing: bool = False, payment_method: str = "") -> CartSummary:
    """
    รายการในตะกร้า + ยอดรวม (สินค้าทั้งหมดดึงใน query เดียว)
    member_pricing=True -> ใช้ราคาสมาชิกถ้าสินค้ามีกำหนดไว้
    """
    lines: list[CartLine] = []
    if cart is not None:
        items = (
            cart.items.select_related("product__category")
            .filter(product__is_active=True)
            .only(
                "id", "quantity", "product__id", "product__name", "product__slug", "product__price",
                "product__pv", "product__member_price", "product__image", "product__stock", "product__track_stock", "product__sku",
                "product__category__name",
            )
        )
        for it in items:
            price = it.product.price
            if member_pricing and it.product.member_price is not None:
                price = it.product.member_price
            lines.append(CartLine(it.id, it.product, it.quantity, price, price * it.quantity))
    subtotal = sum((line.line_total for line in lines), Decimal("0"))
    shipping = shipping_fee_for(subtotal, payment_method)
    total_pv = sum((line.product.pv * line.quantity for line in lines), Decimal("0"))
    return CartSummary(
        lines=lines,
        subtotal=subtotal,
        shipping_fee=shipping,
        total=subtotal + shipping,
        total_pv=total_pv,
        count=sum(line.quantity for line in lines),
    )
