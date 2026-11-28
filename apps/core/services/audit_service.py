"""บันทึกการกระทำของพนักงาน"""
from decimal import Decimal

from django.db.models import Model

from apps.core.models import AuditLog


def _jsonable(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, Model):
        return str(value.pk)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if hasattr(value, "name") and hasattr(value, "url"):  # ไฟล์
        return value.name
    return value


def log(user, action: str, obj: Model, changes: dict | None = None) -> AuditLog:
    return AuditLog.objects.create(
        user=user if getattr(user, "is_authenticated", False) else None,
        action=action,
        target_type=obj._meta.label_lower,
        target_id=str(obj.pk),
        target_label=str(obj)[:255],
        changes={k: _jsonable(v) for k, v in (changes or {}).items()},
    )


def diff(instance: Model, data: dict) -> dict:
    """เทียบค่าเดิมกับค่าใหม่ เก็บเฉพาะฟิลด์ที่เปลี่ยน {field: [เดิม, ใหม่]}"""
    out = {}
    for field, new in data.items():
        old = getattr(instance, field, None)
        if not _same(old, new):
            out[field] = [_jsonable(old), _jsonable(new)]
    return out


def _same(a, b) -> bool:
    # ตัวเลข: 0 กับ 0.00 ถือว่าเท่ากัน
    if isinstance(a, (int, float, Decimal)) and isinstance(b, (int, float, Decimal)) and not isinstance(a, bool):
        return Decimal(str(a)) == Decimal(str(b))
    return _jsonable(a) == _jsonable(b)


def history_for(obj: Model, limit: int = 30):
    return (
        AuditLog.objects.filter(target_type=obj._meta.label_lower, target_id=str(obj.pk))
        .select_related("user")
        .only("action", "changes", "created_at", "user__username", "user__first_name")[:limit]
    )
