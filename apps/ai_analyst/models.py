from decimal import Decimal

from django.conf import settings
from django.db import models


class AIConversation(models.Model):
    """ชุดคำถามต่อเนื่อง (ถามต่อจากคำตอบก่อนหน้าได้)"""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ai_conversations")
    title = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self) -> str:
        return self.title


class AIQuestion(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "รอคิว"
        RUNNING = "running", "กำลังวิเคราะห์"
        DONE = "done", "เสร็จ"
        FAILED = "failed", "ไม่สำเร็จ"

    conversation = models.ForeignKey(AIConversation, on_delete=models.CASCADE, related_name="questions")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ai_questions")
    question = models.TextField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)

    answer = models.TextField(blank=True)          # markdown จาก Claude
    answer_html = models.TextField(blank=True)     # แปลง + ล้าง HTML แล้ว
    charts = models.JSONField(default=list, blank=True)
    tables = models.JSONField(default=list, blank=True)
    steps = models.JSONField(default=list, blank=True)  # เครื่องมือที่ AI เรียก (โปร่งใส ตรวจสอบได้)
    error = models.CharField(max_length=500, blank=True)

    model = models.CharField(max_length=60, blank=True)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    cache_read_tokens = models.PositiveIntegerField(default=0)
    cache_write_tokens = models.PositiveIntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=10, decimal_places=4, default=Decimal("0"))
    duration_ms = models.PositiveIntegerField(default=0)

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]
        indexes = [models.Index(fields=["user", "-created_at"])]

    def __str__(self) -> str:
        return self.question[:60]

    @property
    def is_finished(self) -> bool:
        return self.status in (self.Status.DONE, self.Status.FAILED)
