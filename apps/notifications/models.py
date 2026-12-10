import uuid

from django.conf import settings
from django.db import models

from apps.core.models import TimeStampedModel

from . import events


class LineGroup(TimeStampedModel):
    """กลุ่ม LINE ที่บอทถูกเชิญเข้าไป ต้องให้แอดมินอนุมัติก่อนจึงจะส่งข้อความเข้า (กันข้อมูลหลุดไปกลุ่มอื่น)"""

    class Status(models.TextChoices):
        PENDING = "pending", "รออนุมัติ"
        APPROVED = "approved", "อนุมัติแล้ว"
        REJECTED = "rejected", "ไม่อนุมัติ"
        LEFT = "left", "บอทออกจากกลุ่มแล้ว"

    group_id = models.CharField("รหัสกลุ่ม LINE", max_length=40, unique=True)
    name = models.CharField("ชื่อกลุ่ม", max_length=200, blank=True)
    member_count = models.PositiveIntegerField("จำนวนสมาชิก", null=True, blank=True)
    status = models.CharField("สถานะ", max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    events = models.JSONField("เหตุการณ์ที่รับ", default=list, blank=True)
    show_full_customer = models.BooleanField(
        "แสดงข้อมูลลูกค้าเต็ม", default=False,
        help_text="ปิดไว้ = ชื่อย่อ เบอร์ปิดบางส่วน ไม่มีที่อยู่ (ตามหลัก PDPA)",
    )
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    approved_at = models.DateTimeField("อนุมัติเมื่อ", null=True, blank=True)

    class Meta:
        verbose_name = "กลุ่ม LINE"
        verbose_name_plural = "กลุ่ม LINE"
        ordering = ["status", "-created_at"]

    def __str__(self) -> str:
        return self.name or self.group_id

    def wants(self, event: str) -> bool:
        return self.status == self.Status.APPROVED and (event == events.TEST or event in (self.events or []))

    def event_labels(self) -> list[str]:
        return [events.LABELS.get(e, e) for e in self.events or []]


class LineNotification(models.Model):
    """บันทึกการส่งทุกครั้ง: ดูย้อนหลัง/ส่งซ้ำได้ retry_key กันข้อความซ้ำเมื่อ LINE รับไปแล้วแต่เราไม่ได้คำตอบ"""

    class Status(models.TextChoices):
        QUEUED = "queued", "รอส่ง"
        SENT = "sent", "ส่งแล้ว"
        FAILED = "failed", "ส่งไม่สำเร็จ"

    group = models.ForeignKey(LineGroup, null=True, on_delete=models.SET_NULL, related_name="notifications")
    event = models.CharField("เหตุการณ์", max_length=30)
    reference = models.CharField("อ้างอิง", max_length=60, blank=True)
    status = models.CharField("สถานะ", max_length=20, choices=Status.choices, default=Status.QUEUED, db_index=True)
    retry_key = models.UUIDField(default=uuid.uuid4, editable=False)
    message = models.JSONField("ข้อความที่ส่ง", default=dict)
    attempts = models.PositiveSmallIntegerField("จำนวนครั้งที่ลอง", default=0)
    error = models.CharField("ข้อผิดพลาด", max_length=500, blank=True)
    created_at = models.DateTimeField("สร้างเมื่อ", auto_now_add=True, db_index=True)
    sent_at = models.DateTimeField("ส่งเมื่อ", null=True, blank=True)

    class Meta:
        verbose_name = "ประวัติการแจ้งเตือน LINE"
        verbose_name_plural = "ประวัติการแจ้งเตือน LINE"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.event} {self.reference}"

    @property
    def event_label(self) -> str:
        return events.LABELS.get(self.event, self.event)
