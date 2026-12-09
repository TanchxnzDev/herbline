"""Decorator เช็คสิทธิ์สำหรับหน้าหลังบ้าน ใช้กับทุก view ของ dashboard"""
from functools import wraps
from urllib.parse import quote

from django.conf import settings
from django.contrib.auth.decorators import user_passes_test
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import redirect
from django.urls import reverse

from apps.core.services import otp_service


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
            # รหัสผ่านถูกแล้ว ต้องผ่านรหัสจากแอปอีกขั้น (ครั้งเดียวต่อการล็อกอิน)
            if user.is_authenticated and settings.STAFF_2FA_REQUIRED and not otp_service.is_verified(request):
                url = f"{reverse('core:otp_verify')}?next={quote(request.get_full_path())}"
                if getattr(request, "htmx", False):
                    response = HttpResponse(status=204)
                    response["HX-Redirect"] = url
                    return response
                return redirect(url)
            return login_checked(request, *args, **kwargs)

        return wrapper

    return decorator
