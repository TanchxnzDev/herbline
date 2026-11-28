"""ตัวเลือกที่อยู่ไทยสำหรับฟอร์ม (ดึงเฉพาะ id + ชื่อ)"""
from apps.core.address_models import District, Province, SubDistrict


def has_address_data() -> bool:
    return Province.objects.exists()


def list_provinces():
    return Province.objects.values("id", "name_th").order_by("name_th")


def list_districts(province_id: int):
    return District.objects.filter(province_id=province_id).values("id", "name_th").order_by("name_th")


def list_subdistricts(district_id: int):
    return SubDistrict.objects.filter(district_id=district_id).values("id", "name_th", "postcode").order_by("name_th")


def resolve_subdistrict(subdistrict_id: int) -> SubDistrict | None:
    """ตำบล + อำเภอ + จังหวัด ใน query เดียว"""
    return SubDistrict.objects.select_related("district__province").filter(pk=subdistrict_id).first()
