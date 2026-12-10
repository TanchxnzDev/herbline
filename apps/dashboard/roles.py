"""
บทบาทพนักงาน (Django Group) และสิทธิ์ของแต่ละบทบาท
สร้าง/อัปเดตอัตโนมัติหลัง migrate (signal ใน apps.py) แก้ตรงนี้ที่เดียว
"""
from django.contrib.auth.models import Group, Permission
from django.db.models import Q

ROLES: dict[str, list[str]] = {
    "ผู้ดูแลระบบ": ["*"],
    "ฝ่ายขาย": [
        "orders.view_order", "orders.change_order",
        "billing.view_taxdocument", "billing.add_taxdocument",
        "members.view_member", "members.change_member",
        "catalog.view_product", "catalog.view_stockmovement",
        "dashboard.view_reports", "dashboard.export_data", "dashboard.use_ai",
    ],
    "คลังสินค้า": [
        "orders.view_order", "orders.change_order",
        "catalog.view_product", "catalog.change_product", "catalog.add_product",
        "catalog.view_stockmovement", "catalog.add_stockmovement",
    ],
    "คอนเทนต์": [
        "catalog.view_product", "catalog.change_product",
        "content.*",
    ],
}
OUR_APPS = ("catalog", "content", "orders", "billing", "privacy", "members", "dashboard", "core", "notifications")


def _resolve(codes: list[str]):
    if codes == ["*"]:
        return Permission.objects.filter(Q(content_type__app_label__in=OUR_APPS) | Q(codename__in=[
            "view_user", "add_user", "change_user", "view_group", "change_group",
        ]))
    q = Q(pk__in=[])
    for code in codes:
        app, perm = code.split(".")
        q |= Q(content_type__app_label=app) if perm == "*" else Q(content_type__app_label=app, codename=perm)
    return Permission.objects.filter(q)


def sync_roles(**kwargs) -> None:
    for name, codes in ROLES.items():
        group, _ = Group.objects.get_or_create(name=name)
        group.permissions.set(_resolve(codes))
