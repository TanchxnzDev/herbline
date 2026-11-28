import logging

from asgiref.sync import sync_to_async
from django.contrib import messages
from django.contrib.auth import alogin, login
from django.contrib.auth import views as auth_views
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse, reverse_lazy
from django.views.decorators.http import require_GET

from apps.core.services import login_throttle
from apps.privacy import selectors as privacy_selector
from apps.privacy.models import ConsentRecord
from apps.privacy.services import privacy_service

from .decorators import member_required
from .forms import CeleryPasswordResetForm, DataRequestForm, MemberLoginForm, ProfileForm, RegisterForm
from .selectors import member_selector
from .services import line_service, member_service, referral_service

logger = logging.getLogger(__name__)
LOGIN_BACKEND = "apps.members.backends.MemberLoginBackend"


# ---------------------------------------------------------------------------
# เข้าสู่ระบบ / สมัคร
# ---------------------------------------------------------------------------
class MemberLoginView(auth_views.LoginView):
    template_name = "members/login.html"
    authentication_form = MemberLoginForm
    redirect_authenticated_user = True
    next_page = reverse_lazy("members:dashboard")

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), "line_enabled": line_service.is_configured()}


def register(request):
    if request.user.is_authenticated:
        return redirect("members:dashboard")
    initial = {"sponsor_code": referral_service.current_ref(request)}
    form = RegisterForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            member = member_service.register_member(
                first_name=data["first_name"], last_name=data["last_name"], email=data["email"],
                phone=data["phone"], password=data["password"], sponsor_code=data["sponsor_code"],
            )
        except member_service.RegistrationError as exc:
            form.add_error(None, str(exc))
        else:
            privacy_service.record_consent(member.user, ConsentRecord.Method.REGISTER, request)
            login(request, member.user, backend=LOGIN_BACKEND)
            messages.success(request, f"สมัครสมาชิกสำเร็จ รหัสสมาชิกของคุณคือ {member.code}")
            return redirect("members:dashboard")
    return render(request, "members/register.html", {"form": form, "line_enabled": line_service.is_configured()})


def referral_link(request, code: str):
    """ลิงก์สั้น /r/<รหัส>/ สำหรับแชร์"""
    referral_service.remember_ref(request, code)
    return redirect(request.GET.get("next") if (request.GET.get("next") or "").startswith("/") else "core:home")


# ---------------------------------------------------------------------------
# LINE Login
# ---------------------------------------------------------------------------
@require_GET
def line_login(request):
    if not line_service.is_configured():
        messages.error(request, "ยังไม่ได้เปิดใช้งานการเข้าสู่ระบบด้วย LINE")
        return redirect("members:login")
    url, state = line_service.build_authorize_url()
    request.session[line_service.STATE_KEY] = {**state, "next": request.GET.get("next", "")}
    return redirect(url)


async def line_callback(request):
    """async view: รอ LINE ตอบด้วย httpx โดยไม่บล็อก worker"""
    saved = await request.session.apop(line_service.STATE_KEY, None)
    if not saved or request.GET.get("state") != saved.get("state"):
        return HttpResponseBadRequest("state ไม่ถูกต้อง")
    if request.GET.get("error") or not request.GET.get("code"):
        await sync_to_async(messages.info)(request, "ยกเลิกการเข้าสู่ระบบด้วย LINE")
        return redirect("members:login")
    try:
        profile = await line_service.fetch_profile(request.GET["code"], saved["nonce"])
    except line_service.LineLoginError as exc:
        await sync_to_async(messages.error)(request, str(exc))
        return redirect("members:login")

    user = await request.auser()
    if user.is_authenticated:
        # ล็อกอินอยู่แล้ว -> ผูก LINE กับบัญชีนี้
        member = await sync_to_async(member_selector.get_member)(user)
        try:
            await sync_to_async(member_service.link_line)(member, profile)
            await sync_to_async(messages.success)(request, "ผูกบัญชี LINE เรียบร้อย")
        except (member_service.RegistrationError, AttributeError) as exc:
            await sync_to_async(messages.error)(request, str(exc) or "ผูกบัญชีไม่สำเร็จ")
        return redirect("members:profile")

    ref = await request.session.aget(referral_service.SESSION_KEY, "")
    member, created = await sync_to_async(member_service.get_or_create_line_member)(profile, sponsor_code=ref)
    await alogin(request, member.user, backend=LOGIN_BACKEND)
    if created:
        # ปุ่ม LINE มีข้อความแจ้งว่าการเข้าสู่ระบบถือว่ายอมรับนโยบาย จึงบันทึกเป็นการยินยอมผ่าน LINE
        await sync_to_async(privacy_service.record_consent)(member.user, ConsentRecord.Method.LINE, request)
        await sync_to_async(messages.success)(request, f"ยินดีต้อนรับ รหัสสมาชิกของคุณคือ {member.code} กรุณากรอกเบอร์โทรศัพท์")
        return redirect("members:profile")
    nxt = saved.get("next") or ""
    return redirect(nxt if nxt.startswith("/") else reverse("members:dashboard"))


# ---------------------------------------------------------------------------
# พื้นที่สมาชิก
# ---------------------------------------------------------------------------
@member_required
def dashboard(request):
    member = request.member
    return render(request, "members/dashboard.html", {
        "member": member,
        "stats": member_selector.dashboard_stats(member),
        "orders": member_selector.list_recent_orders(member, limit=5),
        "affiliate_link": referral_service.affiliate_url("/", member.code),
    })


@member_required
def orders(request):
    return render(request, "members/orders.html", {
        "member": request.member, "orders": member_selector.list_recent_orders(request.member, limit=200),
    })


@member_required
def team(request):
    member = request.member
    return render(request, "members/team.html", {
        "member": member,
        "stats": member_selector.dashboard_stats(member),
        "referrals": member_selector.list_direct_referrals(member),
        "affiliate_link": referral_service.affiliate_url("/", member.code),
    })


@member_required
def profile(request):
    member = request.member
    user = member.user
    form = ProfileForm(request.POST or None, initial={
        "first_name": user.first_name, "last_name": user.last_name, "phone": member.phone, "email": user.email,
    })
    if request.method == "POST" and form.is_valid():
        try:
            member_service.update_profile(member, **form.cleaned_data)
        except member_service.RegistrationError as exc:
            form.add_error(None, str(exc))
        else:
            messages.success(request, "บันทึกข้อมูลแล้ว")
            return redirect("members:profile")
    return render(request, "members/profile.html", {
        "member": member, "form": form, "line_enabled": line_service.is_configured(),
    })


@member_required
def privacy(request):
    """สิทธิตาม PDPA: ดาวน์โหลดข้อมูลของตัวเองได้ทันที ส่วนขอแก้/ลบ/คัดค้าน ส่งเป็นคำขอให้พนักงานดำเนินการ"""
    form = DataRequestForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            privacy_service.submit_request(request.user, **form.cleaned_data)
        except privacy_service.PrivacyError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, "ส่งคำขอแล้ว เจ้าหน้าที่จะติดต่อกลับภายใน 30 วัน")
            return redirect("members:privacy")
    return render(request, "members/privacy.html", {
        "member": request.member, "form": form,
        "requests": privacy_selector.requests_for_user(request.user),
        "consent": privacy_selector.latest_consent(request.user),
    })


@member_required
def privacy_export(request):
    data = privacy_service.export_user_data(request.user)
    resp = JsonResponse(data, json_dumps_params={"ensure_ascii": False, "indent": 2})
    resp["Content-Disposition"] = f'attachment; filename="my-data-{request.member.code}.json"'
    return resp


class PasswordResetView(auth_views.PasswordResetView):
    form_class = CeleryPasswordResetForm
    template_name = "members/password_reset.html"
    email_template_name = "members/emails/password_reset.txt"
    subject_template_name = "members/emails/password_reset_subject.txt"
    success_url = reverse_lazy("members:password_reset_done")

    def form_valid(self, form):
        # ขอบ่อยเกิน: ไม่ส่งอีเมล แต่พาไปหน้า "ส่งแล้ว" เหมือนเดิม
        # (ไม่บอกผู้ขอว่าโดนจำกัด กันใช้หน้านี้เดาว่าอีเมลไหนมีบัญชี และกันใช้เว็บเราส่งสแปม)
        throttle = login_throttle.password_reset_throttle()
        email = form.cleaned_data["email"]
        if throttle.locked_for(self.request, email):
            return redirect(self.success_url)
        throttle.hit(self.request, email)
        return super().form_valid(form)
