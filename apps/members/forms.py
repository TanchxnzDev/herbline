import re

from django import forms
from django.contrib.auth.forms import PasswordResetForm
from django.contrib.auth.password_validation import validate_password

from apps.core.forms import ThrottledAuthenticationForm


class MemberLoginForm(ThrottledAuthenticationForm):
    username = forms.CharField(label="รหัสสมาชิก / เบอร์โทร / อีเมล", max_length=150)
    error_messages = {
        "invalid_login": "ข้อมูลเข้าสู่ระบบไม่ถูกต้อง",
        "inactive": "บัญชีนี้ถูกระงับ",
    }


class RegisterForm(forms.Form):
    first_name = forms.CharField(label="ชื่อ", max_length=150)
    last_name = forms.CharField(label="นามสกุล", max_length=150)
    phone = forms.CharField(label="เบอร์โทรศัพท์", max_length=20)
    email = forms.EmailField(label="อีเมล", required=False, help_text="ใช้รับยืนยันคำสั่งซื้อและรีเซ็ตรหัสผ่าน")
    password = forms.CharField(label="รหัสผ่าน", widget=forms.PasswordInput, min_length=8)
    sponsor_code = forms.CharField(label="รหัสผู้แนะนำ", max_length=30, required=False)
    accept = forms.BooleanField(label="ยอมรับเงื่อนไขการเป็นสมาชิกและนโยบายความเป็นส่วนตัว")

    def clean_phone(self):
        digits = re.sub(r"\D", "", self.cleaned_data["phone"])
        if not re.fullmatch(r"0\d{8,9}", digits):
            raise forms.ValidationError("กรุณากรอกเบอร์โทรศัพท์ 9-10 หลัก ขึ้นต้นด้วย 0")
        return digits

    def clean_password(self):
        password = self.cleaned_data["password"]
        validate_password(password)
        return password


class ProfileForm(forms.Form):
    first_name = forms.CharField(label="ชื่อ", max_length=150)
    last_name = forms.CharField(label="นามสกุล", max_length=150, required=False)
    phone = forms.CharField(label="เบอร์โทรศัพท์", max_length=20)
    email = forms.EmailField(label="อีเมล", required=False)

    def clean_phone(self):
        digits = re.sub(r"\D", "", self.cleaned_data["phone"])
        if not re.fullmatch(r"0\d{8,9}", digits):
            raise forms.ValidationError("กรุณากรอกเบอร์โทรศัพท์ 9-10 หลัก ขึ้นต้นด้วย 0")
        return digits


class CeleryPasswordResetForm(PasswordResetForm):
    """ส่งอีเมลรีเซ็ตรหัสผ่านผ่าน Celery (ไม่ให้หน้าเว็บรอ SMTP)"""

    def send_mail(self, subject_template_name, email_template_name, context, from_email, to_email,
                  html_email_template_name=None):
        from .tasks import send_password_reset_email_task

        # ส่งเฉพาะค่าที่แปลงเป็น JSON ได้ (ตัด object user ออก)
        safe = {k: context[k] for k in ("email", "domain", "site_name", "uid", "token", "protocol") if k in context}
        send_password_reset_email_task.delay(subject_template_name, email_template_name, safe, from_email, to_email)


class DataRequestForm(forms.Form):
    KIND_CHOICES = [
        ("correct", "ขอแก้ไขข้อมูล"),
        ("delete", "ขอลบข้อมูล / ปิดบัญชี"),
        ("object", "คัดค้าน / ขอให้หยุดใช้ข้อมูล"),
    ]
    kind = forms.ChoiceField(label="ต้องการ", choices=KIND_CHOICES)
    details = forms.CharField(label="รายละเอียด (ไม่บังคับ)", required=False, max_length=2000,
                              widget=forms.Textarea(attrs={"rows": 3}))
