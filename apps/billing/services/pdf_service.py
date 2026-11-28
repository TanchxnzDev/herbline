"""
สร้าง PDF ของเอกสารด้วย WeasyPrint (จัดสระ/วรรณยุกต์ภาษาไทยถูกต้องผ่าน Pango/HarfBuzz)

WeasyPrint ต้องใช้ไลบรารี Pango ของระบบ: มีใน Docker/Linux แต่ไม่มีบน Windows ทั่วไป
ถ้าใช้ไม่ได้ คืน None แล้วให้ระบบส่งลิงก์หน้าเอกสาร (ลูกค้ากดพิมพ์/บันทึก PDF จาก browser ได้) แทน
"""
import functools
import logging
from pathlib import Path

from django.contrib.staticfiles import finders
from django.template.loader import render_to_string

from apps.billing.models import TaxDocument

from . import document_service

logger = logging.getLogger(__name__)


@functools.cache  # ลอง import ครั้งเดียวต่อ process (import ที่ล้มเหลวไม่ถูกจำ จะลองใหม่ทุกครั้งถ้าไม่ cache)
def _weasyprint():
    try:
        import weasyprint
    except (ImportError, OSError) as exc:  # OSError = หา Pango ไม่เจอ
        logger.info("WeasyPrint unavailable: %s", exc)
        return None
    return weasyprint


def is_available() -> bool:
    return _weasyprint() is not None


def font_base_url() -> str:
    """ที่อยู่โฟลเดอร์ฟอนต์บนดิสก์ (PDF อ่านไฟล์ตรง ไม่โหลดผ่านเว็บ)"""
    path = finders.find("fonts/NotoSansThai-Regular.woff2")
    return Path(path).parent.as_uri() + "/"


def render_html(doc: TaxDocument, **extra) -> str:
    return render_to_string("billing/document.html", {
        "doc": doc, "amount_words": document_service.baht_text(doc.total), **extra,
    })


def render_pdf(doc: TaxDocument) -> bytes | None:
    weasyprint = _weasyprint()
    if weasyprint is None:
        return None
    html = render_html(doc, font_base=font_base_url())
    return weasyprint.HTML(string=html).write_pdf()


def filename(doc: TaxDocument) -> str:
    return f"{doc.number}.pdf"
