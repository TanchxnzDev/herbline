"""ใครดูคำสั่งซื้อ (และเอกสารของคำสั่งซื้อ) ได้บ้าง ใช้ร่วมกันระหว่างหน้าคำสั่งซื้อกับหน้าใบเสร็จ"""
MY_ORDERS_KEY = "my_orders"  # public_id ของคำสั่งซื้อที่ลูกค้าทั่วไปสร้างใน session นี้


def can_view_order(request, order) -> bool:
    if request.user.is_authenticated and (order.user_id == request.user.pk or request.user.is_staff):
        return True
    return str(order.public_id) in request.session.get(MY_ORDERS_KEY, [])
