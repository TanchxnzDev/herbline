from .services.referral_service import remember_ref


class ReferralMiddleware:
    """จำ ?ref=รหัสสมาชิก จากลิงก์ Affiliate ไว้ใน session (ไม่ query ฐานข้อมูล ตรวจรหัสตอนใช้งานจริง)"""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        code = request.GET.get("ref")
        if code and request.method == "GET":
            remember_ref(request, code)
        return self.get_response(request)
