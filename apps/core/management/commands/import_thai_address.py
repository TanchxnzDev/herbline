"""
นำเข้าข้อมูลจังหวัด/อำเภอ/ตำบล จากไฟล์ JSON (kongvut/thai-province-data, MIT License)

    python manage.py import_thai_address data/thai_address

ต้องมีไฟล์ province.json, district.json, sub_district.json ในโฟลเดอร์นั้น
"""
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.core.address_models import District, Province, SubDistrict


def _load(folder: Path, *names: str) -> list[dict]:
    for name in names:
        path = folder / name
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    raise CommandError(f"ไม่พบไฟล์ {' หรือ '.join(names)} ใน {folder}")


def _name(row: dict, lang: str) -> str:
    """รองรับทั้งรูปแบบเก่า (name_th) และใหม่ (name: {th, en})"""
    if isinstance(row.get("name"), dict):
        return row["name"].get(lang) or ""
    return row.get(f"name_{lang}") or ""


class Command(BaseCommand):
    help = "นำเข้าข้อมูลที่อยู่ประเทศไทย"

    def add_arguments(self, parser):
        parser.add_argument("folder")

    @transaction.atomic
    def handle(self, folder, **opts):
        folder = Path(folder)
        provinces = _load(folder, "province.json", "api_province.json")
        districts = _load(folder, "district.json", "api_amphure.json")
        subdistricts = _load(folder, "sub_district.json", "api_tambon.json")

        SubDistrict.objects.all().delete()
        District.objects.all().delete()
        Province.objects.all().delete()

        Province.objects.bulk_create(
            Province(id=p["id"], name_th=_name(p, "th"), name_en=_name(p, "en")) for p in provinces if not p.get("deleted_at")
        )
        District.objects.bulk_create(
            District(id=d["id"], province_id=d["province_id"], name_th=_name(d, "th"), name_en=_name(d, "en"))
            for d in districts
            if not d.get("deleted_at")
        )
        SubDistrict.objects.bulk_create(
            (
                SubDistrict(
                    id=s["id"],
                    district_id=s.get("district_id") or s.get("amphure_id"),
                    name_th=_name(s, "th"),
                    name_en=_name(s, "en"),
                    postcode=str(s.get("zip_code") or "")[:5],
                )
                for s in subdistricts
                if not s.get("deleted_at")
            ),
            batch_size=2000,
        )
        self.stdout.write(self.style.SUCCESS(
            f"จังหวัด {Province.objects.count()} | อำเภอ {District.objects.count()} | ตำบล {SubDistrict.objects.count()}"
        ))
