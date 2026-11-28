from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.shortcuts import redirect
from django.urls import reverse

from .selectors.member_selector import get_member


def member_required(view_func):
    """ต้องล็อกอินเป็นสมาชิก; ส่ง member เข้า view เป็น request.member"""

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path(), reverse("members:login"))
        member = get_member(request.user)
        if member is None:
            # พนักงานที่ไม่ใช่สมาชิก
            return redirect("core:dashboard" if request.user.is_staff else "core:home")
        request.member = member
        return view_func(request, *args, **kwargs)

    return wrapper
