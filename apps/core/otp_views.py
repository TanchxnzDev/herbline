"""หน้ายืนยันตัวตน 2 ขั้นของพนักงาน (หลังใส่รหัสผ่านถูกแล้ว)"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

from .services import audit_service, login_throttle, otp_service

_BACKUP_SESSION = "otp_new_backup_codes"


def _throttle():
    # ทุกรหัสมีโอกาสเดาถูก 3 ใน 1,000,000: จำกัด 5 ครั้งต่อบัญชีใน 15 นาที
    return login_throttle.Throttle("otp", limit_per_id=5, limit_per_ip=20, window=900, lockout=900)


def _next(request) -> str:
    target = request.POST.get("next") or request.GET.get("next") or ""
    if url_has_allowed_host_and_scheme(target, {request.get_host()}, require_https=request.is_secure()):
        return target
    return reverse("core:dashboard")


def _staff(request):
    if not request.user.is_staff:
        raise PermissionDenied


@login_required(login_url="core:login")
def otp_verify(request):
    _staff(request)
    if not otp_service.is_set_up(request.user):
        return redirect(f"{reverse('core:otp_setup')}?next={_next(request)}")
    if otp_service.is_verified(request):
        return redirect(_next(request))
    error = ""
    throttle, ident = _throttle(), str(request.user.pk)
    if request.method == "POST":
        wait = throttle.locked_for(request, ident)
        if wait:
            error = login_throttle.wait_message(wait)
        elif otp_service.verify(request.user, request.POST.get("code", "")):
            throttle.reset(request, ident)
            otp_service.mark_verified(request)
            return redirect(_next(request))
        else:
            wait = throttle.hit(request, ident)
            error = login_throttle.wait_message(wait) if wait else "รหัสไม่ถูกต้อง หรือหมดเวลาแล้ว"
    return render(request, "core/otp_verify.html", {"error": error, "next": _next(request)})


@login_required(login_url="core:login")
def otp_setup(request):
    _staff(request)
    if otp_service.is_set_up(request.user):
        codes = request.session.pop(_BACKUP_SESSION, None)
        if codes:
            return render(request, "core/otp_backup_codes.html", {"codes": codes, "next": _next(request)})
        return redirect(_next(request))
    device = otp_service.start_setup(request.user)
    error = ""
    if request.method == "POST":
        throttle, ident = _throttle(), str(request.user.pk)
        wait = throttle.locked_for(request, ident)
        codes = None if wait else otp_service.confirm_setup(request.user, request.POST.get("code", ""))
        if codes:
            throttle.reset(request, ident)
            otp_service.mark_verified(request)
            audit_service.log(request.user, "staff.otp_setup", request.user, {})
            request.session[_BACKUP_SESSION] = codes
            return redirect(f"{reverse('core:otp_setup')}?next={_next(request)}")
        wait = wait or throttle.hit(request, ident)
        error = login_throttle.wait_message(wait) if wait else "รหัสไม่ถูกต้อง ตรวจเวลาในโทรศัพท์ให้ตรง แล้วลองรหัสใหม่"
    return render(request, "core/otp_setup.html", {
        "qr": otp_service.qr_svg(device), "secret": device.secret, "error": error, "next": _next(request),
    })


def reset_for(request, user) -> None:
    """ใช้จากหน้าพนักงานในหลังบ้าน"""
    if otp_service.reset(user):
        audit_service.log(request.user, "staff.otp_reset", user, {})
        messages.success(request, f"ล้างการยืนยันตัวตน 2 ขั้นของ {user.get_username()} แล้ว ตั้งใหม่ตอนล็อกอินครั้งถัดไป")
