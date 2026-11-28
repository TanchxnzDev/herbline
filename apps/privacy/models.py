"""
PDPA: หลักฐานการยินยอม และคำขอใช้สิทธิของเจ้าของข้อมูล (ดู/แก้/ลบ/คัดค้าน)
กฎหมายให้ตอบคำขอภายใน 30 วัน และต้องพิสูจน์ได้ว่าใครยอมรับนโยบายฉบับไหน เมื่อไร
"""
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.models import TimeStampedModel

RESPONSE_DAYS = 30


class ConsentRecord(models.Model):
    class Method(models.TextChoices):
        REGISTER = "register", "สมัครสมาชิก"
        LINE = "line", "เข้าสู่ระบบด้วย LINE"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="consents")
    policy_version = models.CharField("ฉบับนโยบาย", max_length=20)
    method = models.CharField("ช่องทาง", max_length=20, choices=Method.choices)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    accepted_at = models.DateTimeField("ยอมรับเมื่อ", default=timezone.now)

    class Meta:
        ordering = ["-accepted_at"]
        verbose_name = "การยินยอม"
        verbose_name_plural = "การยินยอม"

    def __str__(self) -> str:
        return f"{self.user_id} v{self.policy_version}"


class DataRequest(TimeStampedModel):
    class Kind(models.TextChoices):
        ACCESS = "access", "ขอสำเนาข้อมูลของฉัน"
        CORRECT = "correct", "ขอแก้ไขข้อมูล"
        DELETE = "delete", "ขอลบข้อมูล / ปิดบัญชี"
        OBJECT = "object", "คัดค้าน / ขอให้หยุดใช้ข้อมูล"

    class Status(models.TextChoices):
        NEW = "new", "รอดำเนินการ"
        DONE = "done", "ดำเนินการแล้ว"
        REJECTED = "rejected", "ปฏิเสธ"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    member_code = models.CharField("รหัสสมาชิก", max_length=20, blank=True)  # เก็บไว้แม้บัญชีถูกปิดบังข้อมูลแล้ว
    kind = models.CharField("ประเภท", max_length=20, choices=Kind.choices)
    details = models.TextField("รายละเอียด", blank=True)
    status = models.CharField("สถานะ", max_length=20, choices=Status.choices, default=Status.NEW, db_index=True)
    due_at = models.DateTimeField("ต้องตอบภายใน")
    handled_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    handled_at = models.DateTimeField(null=True, blank=True)
    staff_note = models.TextField("บันทึกของพนักงาน", blank=True)

    class Meta:
        ordering = ["status", "due_at"]
        verbose_name = "คำขอเกี่ยวกับข้อมูลส่วนบุคคล"
        verbose_name_plural = "คำขอเกี่ยวกับข้อมูลส่วนบุคคล"

    def __str__(self) -> str:
        return f"{self.get_kind_display()} {self.member_code}"

    def save(self, *args, **kwargs):
        if not self.due_at:
            self.due_at = timezone.now() + timedelta(days=RESPONSE_DAYS)
        super().save(*args, **kwargs)

    @property
    def is_overdue(self) -> bool:
        return self.status == self.Status.NEW and timezone.now() > self.due_at
