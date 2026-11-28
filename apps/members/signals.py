from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver

from apps.orders.models import Cart
from apps.orders.services.cart_service import CART_SESSION_KEY


@receiver(user_logged_in)
def attach_cart_on_login(sender, request, user, **kwargs):
    """ตะกร้าที่หยิบไว้ก่อนล็อกอิน -> ผูกกับบัญชี (ไม่หายเมื่อเข้าสู่ระบบ)"""
    if request is None:
        return
    cart_id = request.session.get(CART_SESSION_KEY)
    if cart_id:
        Cart.objects.filter(pk=cart_id, user__isnull=True).update(user=user)
