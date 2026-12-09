from django.db import models


class TimeStampedModel(models.Model):
    """Base model ที่ทุกตารางใช้: มีเวลาสร้าง/แก้ไขอัตโนมัติ"""

    created_at = models.DateTimeField("สร้างเมื่อ", auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField("แก้ไขเมื่อ", auto_now=True)

    class Meta:
        abstract = True


# โมเดลที่อยู่แยกไฟล์ไว้ ให้ Django มองเห็นผ่าน models.py
from .address_models import District, Province, SubDistrict  # noqa: E402,F401


class AuditLog(models.Model):
    """บันทึกว่าพนักงานคนไหนแก้อะไร เมื่อไร (ตรวจย้อนหลังได้)"""

    user = models.ForeignKey("auth.User", null=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField("การกระทำ", max_length=50)
    target_type = models.CharField(max_length=50)
    target_id = models.CharField(max_length=50)
    target_label = models.CharField(max_length=255, blank=True)
    changes = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["target_type", "target_id"])]
        verbose_name = "ประวัติการแก้ไข"
        verbose_name_plural = "ประวัติการแก้ไข"

    def __str__(self) -> str:
        return f"{self.action} {self.target_type}:{self.target_id}"


from .otp_models import StaffOTP  # noqa: E402,F401
