"""บันทึกเนื้อหาจากหลังบ้าน: ล้าง HTML + slug + AuditLog"""
import re

from django.db import transaction
from django.db.models import FileField
from django.db.models import Model
from django.utils.html import linebreaks

from apps.core.services import audit_service
from apps.core.services.text_service import clean_html, strip_emoji, unique_slug

HTML_FIELDS = ("body", "description")
TEXT_FIELDS = ("title", "excerpt", "lead")


@transaction.atomic
def save(instance: Model, data: dict, *, user) -> Model:
    is_new = instance.pk is None
    for f in HTML_FIELDS:
        if f in data and isinstance(data[f], str):
            text = data[f]
            # พิมพ์ข้อความธรรมดา (ไม่มีแท็ก) -> แปลงการขึ้นบรรทัดเป็นย่อหน้าให้
            if text.strip() and not re.search(r"<[a-zA-Z][^>]*>", text):
                text = linebreaks(text)
            data[f] = clean_html(text)
    for f in TEXT_FIELDS:
        if f in data and isinstance(data[f], str):
            data[f] = strip_emoji(data[f])
    changes = {} if is_new else audit_service.diff(instance, {k: v for k, v in data.items() if k not in HTML_FIELDS})
    for field, value in data.items():
        # ช่องไฟล์: ฟอร์มส่ง False มาเมื่อกด 'ล้างไฟล์' -> เก็บเป็นค่าว่าง
        if value is False and isinstance(instance._meta.get_field(field), FileField):
            value = ""
        setattr(instance, field, value)
    if hasattr(instance, "slug") and not instance.slug:
        instance.slug = unique_slug(type(instance), getattr(instance, "title", ""), fallback=f"item-{type(instance).__name__.lower()}")
    instance.save()
    audit_service.log(user, f"{instance._meta.model_name}.{'create' if is_new else 'update'}", instance, changes)
    return instance


@transaction.atomic
def delete(instance: Model, *, user) -> None:
    audit_service.log(user, f"{instance._meta.model_name}.delete", instance, {})
    instance.delete()
