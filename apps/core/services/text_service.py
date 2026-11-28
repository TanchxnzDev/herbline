"""ตัวช่วยจัดการข้อความที่ใช้ร่วมกันหลาย app"""
import re

import nh3
from django.db.models import Model
from django.utils.text import slugify

# แท็กที่อนุญาตในเนื้อหาที่พนักงานพิมพ์ / นำเข้า (กัน XSS)
_ALLOWED_TAGS = {
    "p", "br", "strong", "b", "em", "i", "u", "ul", "ol", "li", "h2", "h3", "h4",
    "a", "img", "blockquote", "table", "thead", "tbody", "tr", "th", "td", "hr", "span", "figure", "figcaption", "div",
    "code", "pre",
}
_ALLOWED_ATTRS = {
    "a": {"href", "title", "target"},
    "img": {"src", "alt", "width", "height", "loading"},
    "td": {"colspan", "rowspan"},
    "th": {"colspan", "rowspan"},
    "div": {"class"},
}


# อิโมจิ / สัญลักษณ์ตกแต่ง (ระบบนี้ไม่ใช้อิโมจิ)
_EMOJI = re.compile("[🀀-🫿☀-➿️‍]")


def strip_emoji(text: str) -> str:
    return re.sub(r"[ 	]{2,}", " ", _EMOJI.sub("", text or "")).strip()


def clean_html(html: str) -> str:
    """ล้าง HTML ให้เหลือเฉพาะแท็กที่ปลอดภัย และตัดอิโมจิออก"""
    if not html:
        return ""
    html = _EMOJI.sub("", html)
    return nh3.clean(
        html,
        tags=_ALLOWED_TAGS,
        attributes=_ALLOWED_ATTRS,
        url_schemes={"http", "https", "mailto", "tel"},
        link_rel="noopener noreferrer",
    ).strip()


def unique_slug(model: type[Model], text: str, *, fallback: str, max_length: int = 100, exclude_pk=None) -> str:
    """
    สร้าง slug ภาษาอังกฤษที่ไม่ซ้ำ (ภาษาไทยมีสระ/วรรณยุกต์ที่ slugify ตัดทิ้ง ทำให้ slug เพี้ยน
    จึงใช้เฉพาะส่วนอังกฤษในชื่อ ถ้าไม่มีให้ใช้ fallback เช่น 'p-1720257190')
    """
    base = slugify(text)[:max_length].strip("-") or fallback
    qs = model._default_manager.all()
    if exclude_pk is not None:
        qs = qs.exclude(pk=exclude_pk)
    # ดึง slug ที่ขึ้นต้นเหมือนกันมาครั้งเดียว แทนการ query วนทีละตัว
    taken = set(qs.filter(slug__startswith=base).values_list("slug", flat=True))
    if base not in taken:
        return base
    n = 2
    while f"{base}-{n}" in taken:
        n += 1
    return f"{base}-{n}"
