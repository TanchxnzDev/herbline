"""Decorator เช็คสิทธิ์สำหรับหน้าหลังบ้าน ใช้กับทุก view ของ dashboard"""
from functools import wraps

from django.contrib.auth.decorators import user_passes_test
from django.core.exceptions import PermissionDenied


def staff_required(perm: str | None = None):
    """
    ต้องเป็นพนักงาน (is_staff) และถ้าระบุ perm ต้องมีสิทธิ์นั้นด้วย

    ตัวอย่าง:
        @staff_required()
        @staff_required("orders.change_order")
    """

    def decorator(view_func):
        # ยังไม่ล็อกอิน -> พาไปหน้า login พนักงาน
        login_checked = user_passes_test(lambda u: u.is_authenticated)(view_func)

        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            user = request.user
            # ล็อกอินแล้วแต่ไม่ใช่พนักงาน / ไม่มีสิทธิ์ -> 403
            # (ถ้าส่งกลับหน้า login จะวนไม่จบ เพราะหน้า login จะพากลับมาที่หลังบ้านอีก)
            if user.is_authenticated and (not user.is_staff or (perm and not user.has_perm(perm))):
                raise PermissionDenied
            return login_checked(request, *args, **kwargs)

        return wrapper

    return decorator
