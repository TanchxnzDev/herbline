from django import forms
from django.contrib.auth.forms import AuthenticationForm

from .services import login_throttle


class ThrottledAuthenticationForm(AuthenticationForm):
    """
    ฟอร์มล็อกอินที่นับครั้งทำผิด ใช้ทั้งหน้าพนักงานและหน้าสมาชิก
    ถ้าถูกล็อกอยู่จะไม่เรียก authenticate เลย (ไม่เสียเวลา hash รหัสผ่าน และไม่บอกว่ารหัสถูกหรือผิด)
    """

    throttled_message = ""  # ให้เทมเพลตแยกได้ว่าถูกล็อก หรือแค่รหัสผิด

    def _locked(self, seconds: int) -> forms.ValidationError:
        self.throttled_message = login_throttle.wait_message(seconds)
        return forms.ValidationError(self.throttled_message, code="throttled")

    def clean(self):
        throttle = login_throttle.login_throttle()
        ident = self.cleaned_data.get("username") or ""
        wait = throttle.locked_for(self.request, ident)
        if wait:
            raise self._locked(wait)
        try:
            cleaned = super().clean()
        except forms.ValidationError as exc:
            wait = throttle.hit(self.request, ident)
            if wait:
                raise self._locked(wait) from exc
            raise
        throttle.reset(self.request, ident)
        return cleaned
