"""จัดการบัญชีพนักงาน"""
from django.db import transaction

from apps.core.services import audit_service


@transaction.atomic
def save_staff(form, *, user):
    """form = StaffUserForm ที่ผ่าน is_valid แล้ว"""
    is_new = form.instance.pk is None
    staff = form.save(commit=False)
    staff.is_staff = True
    if form.cleaned_data.get("password"):
        staff.set_password(form.cleaned_data["password"])
    staff.save()
    form.save_m2m()
    audit_service.log(user, "staff.create" if is_new else "staff.update", staff, {
        "groups": [g.name for g in staff.groups.all()], "is_active": staff.is_active,
    })
    return staff
