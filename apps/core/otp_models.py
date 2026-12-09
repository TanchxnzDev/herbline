from django.conf import settings
from django.db import models


class StaffOTP(models.Model):
    """
    ยืนยันตัวตน 2 ขั้นของพนักงาน (รหัส 6 หลักจากแอป Authenticator ตามมาตรฐาน TOTP)

    secret เก็บแบบอ่านได้ เพราะต้องใช้คำนวณรหัสทุกครั้ง (เหมือน django-otp) จึงต้องป้องกันฐานข้อมูลเอง
    ส่วนรหัสสำรองเก็บเป็น hash ใช้ได้ครั้งเดียว
    """

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="staff_otp")
    secret = models.CharField(max_length=64)
    confirmed_at = models.DateTimeField("ตั้งค่าเสร็จเมื่อ", null=True, blank=True)
    # time step ล่าสุดที่ใช้ไปแล้ว: รหัสเดิมใช้ซ้ำไม่ได้ (กันคนแอบดูแล้วเอาไปใช้ต่อ)
    last_step = models.BigIntegerField(default=0)
    backup_codes = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "ยืนยันตัวตน 2 ขั้น"
        verbose_name_plural = "ยืนยันตัวตน 2 ขั้น"

    def __str__(self) -> str:
        return f"2FA {self.user_id}"
