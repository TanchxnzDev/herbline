"""
นำเข้าข้อความของหน้าเนื้อหาคงที่จากเว็บเดิม (เฉพาะข้อความ ไม่รวมรูป)

เว็บเดิมวางเนื้อหาใน <div class="textbox"> หลายกล่อง ปนกับเมนู/ส่วนท้าย
จึงคัดเฉพาะกล่องที่มีข้อความยาวพอและไม่ใช่ส่วนหัว/ท้ายเว็บ แล้วล้าง HTML ก่อนบันทึก
หลังนำเข้า พนักงานควรตรวจ/แก้ไขในหลังบ้านอีกครั้ง
"""
from __future__ import annotations

import logging
import re
import time

import requests
from bs4 import BeautifulSoup
from django.db import transaction

from apps.content.models import Page
from apps.core.services.text_service import clean_html

logger = logging.getLogger(__name__)

LEGACY_BASE = "https://www.herblinebloom.com/"

# slug ใหม่ -> (path เดิม, หัวข้อ, eyebrow, ลำดับ)
LEGACY_PAGES: dict[str, tuple[str, str, str, int]] = {
    "about": ("about.html", "เกี่ยวกับเรา", "About us", 1),
    "theory": ("ทฤษฎีเวชศาสตร์สมุฎฐาน.html", "ทฤษฎีเวชศาสตร์สมุฏฐาน", "Theory", 2),
    "factory": ("Factory.html", "โรงงานผลิต", "Factory", 3),
    "affiliate": ("affilation.html", "แผนรายได้สมาชิก", "Business plan", 4),
}
# หน้าที่ยังไม่พบ URL บนเว็บเดิม: สร้างหน้าว่างไว้ให้พนักงานเติม
PLACEHOLDER_PAGES: dict[str, tuple[str, str, int]] = {
    "museum": ("พิพิธภัณฑ์เครื่องยาไทย", "Museum", 5),
    "contact": ("ติดต่อเรา", "Contact", 6),
}

_SKIP_MARKERS = ("CONTACT US", "เมนูหลัก", "Copyright", "สมัครสมาชิก", "เข้าสู่ระบบ", "Power By", "19/136-138")
_MIN_TEXT = 40


def extract_page_body(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    parts: list[str] = []
    seen: set[str] = set()
    for box in soup.find_all("div", class_="textbox"):
        # ข้ามกล่องที่ซ้อนอยู่ในกล่องอื่น (จะได้จากกล่องแม่อยู่แล้ว)
        if box.find_parent("div", class_="textbox"):
            continue
        text = re.sub(r"\s+", " ", box.get_text(" ", strip=True))
        if len(text) < _MIN_TEXT or any(m in text for m in _SKIP_MARKERS) or text in seen:
            continue
        seen.add(text)
        cleaned = clean_html(box.decode_contents())
        if cleaned:
            parts.append(f"<div>{cleaned}</div>" if not cleaned.startswith("<") else cleaned)
    return "\n".join(parts)


def import_legacy_pages() -> dict[str, str]:
    """คืนค่า {slug: สถานะ}; หน้าที่มีอยู่แล้วและถูกแก้ไขแล้วจะไม่ถูกเขียนทับ"""
    session = requests.Session()
    session.headers["User-Agent"] = "HerblineMigration/1.0"
    existing = Page.objects.in_bulk(list(LEGACY_PAGES) + list(PLACEHOLDER_PAGES), field_name="slug")
    status: dict[str, str] = {}

    for slug, (path, title, eyebrow, order) in LEGACY_PAGES.items():
        if slug in existing:
            status[slug] = "มีอยู่แล้ว (ไม่เขียนทับ)"
            continue
        try:
            time.sleep(0.5)
            resp = session.get(LEGACY_BASE + path, timeout=30)
            resp.raise_for_status()
        except requests.RequestException as exc:
            status[slug] = f"ผิดพลาด: {exc}"
            continue
        body = extract_page_body(resp.text)
        with transaction.atomic():
            Page.objects.create(slug=slug, title=title, eyebrow=eyebrow, body=body, sort_order=order)
        status[slug] = f"นำเข้าแล้ว ({len(body)} ตัวอักษร)"

    Page.objects.bulk_create([
        Page(slug=slug, title=title, eyebrow=eyebrow, sort_order=order)
        for slug, (title, eyebrow, order) in PLACEHOLDER_PAGES.items()
        if slug not in existing
    ])
    for slug in PLACEHOLDER_PAGES:
        status.setdefault(slug, "มีอยู่แล้ว" if slug in existing else "สร้างหน้าว่าง")
    logger.info("นำเข้าหน้าเนื้อหา: %s", status)
    return status
