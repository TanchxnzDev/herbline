from django.conf import settings
from django.db import models

from apps.core.models import TimeStampedModel


class Member(TimeStampedModel):
    """
    สมาชิก (ผูกกับ User 1:1) พร้อมสายงานผู้แนะนำ

    path เก็บเส้นทางจากต้นสายถึงตัวเอง เช่น "/1/5/23/" ทำให้หา "ทีมทั้งหมดใต้ฉัน"
    ได้ด้วย query เดียว (path__startswith) ไม่ต้องวนหาทีละชั้น (ใช้ในเฟส 5 คำนวณค่าคอม)
    """

    class Status(models.TextChoices):
        ACTIVE = "active", "ใช้งาน"
        SUSPENDED = "suspended", "ระงับ"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="member")
    code = models.CharField("รหัสสมาชิก", max_length=20, unique=True, blank=True)
    phone = models.CharField("เบอร์โทรศัพท์", max_length=20, blank=True, db_index=True)
    sponsor = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="referrals", verbose_name="ผู้แนะนำ"
    )
    path = models.CharField(max_length=500, blank=True, db_index=True)
    depth = models.PositiveIntegerField(default=0)
    status = models.CharField("สถานะ", max_length=20, choices=Status.choices, default=Status.ACTIVE, db_index=True)

    line_user_id = models.CharField(max_length=64, unique=True, null=True, blank=True)
    line_display_name = models.CharField(max_length=150, blank=True)
    line_picture_url = models.URLField(max_length=500, blank=True)

    legacy_code = models.CharField("รหัสสมาชิกระบบเดิม", max_length=30, blank=True, db_index=True)

    class Meta:
        verbose_name = "สมาชิก"
        verbose_name_plural = "สมาชิก"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.code} {self.display_name}"

    @property
    def display_name(self) -> str:
        return self.user.get_full_name() or self.line_display_name or self.code

    @property
    def is_active_member(self) -> bool:
        return self.status == self.Status.ACTIVE
