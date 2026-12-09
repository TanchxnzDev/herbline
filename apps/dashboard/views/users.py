from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.core import otp_views
from apps.core.decorators import staff_required
from apps.core.services import audit_service, otp_service

from ..forms import StaffUserForm
from ..roles import ROLES
from ..selectors import list_selector
from ..services import staff_service

User = get_user_model()


@staff_required("dashboard.manage_staff")
def user_list(request):
    return render(request, "dashboard/users/list.html", {
        "users": list_selector.staff_users(),
        "roles": [(g, ROLES.get(g.name, [])) for g in Group.objects.order_by("name")],
    })


@staff_required("dashboard.manage_staff")
def user_edit(request, pk: int | None = None):
    instance = get_object_or_404(User, pk=pk, is_staff=True) if pk else User(is_active=True)
    if instance.is_superuser and not request.user.is_superuser:
        messages.error(request, "แก้ไขผู้ดูแลสูงสุดไม่ได้")
        return redirect("dashboard:users")
    form = StaffUserForm(request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        if instance.pk == request.user.pk and not form.cleaned_data["is_active"]:
            form.add_error("is_active", "ปิดบัญชีตัวเองไม่ได้")
        else:
            staff = staff_service.save_staff(form, user=request.user)
            messages.success(request, f"บันทึก {staff.username} แล้ว")
            return redirect("dashboard:users")
    return render(request, "dashboard/users/edit.html", {
        "form": form, "obj": instance, "history": audit_service.history_for(instance) if instance.pk else [],
        "otp_set_up": otp_service.is_set_up(instance) if instance.pk else False,
    })


@require_POST
@staff_required("dashboard.manage_staff")
def user_otp_reset(request, pk: int):
    """พนักงานทำโทรศัพท์หาย: ล้างการยืนยันตัวตน 2 ขั้น ให้ตั้งใหม่ตอนล็อกอินครั้งถัดไป"""
    staff = get_object_or_404(User, pk=pk, is_staff=True)
    if staff.is_superuser and not request.user.is_superuser:
        messages.error(request, "แก้ไขผู้ดูแลสูงสุดไม่ได้")
    else:
        otp_views.reset_for(request, staff)
    return redirect("dashboard:user_edit", pk=pk)
