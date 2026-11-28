from .services.cart_service import CART_COUNT_KEY


def cart(request):
    """จำนวนสินค้าในตะกร้าจาก session (ไม่ query ฐานข้อมูล)"""
    return {"cart_count": request.session.get(CART_COUNT_KEY, 0)}
