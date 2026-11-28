"""
นำเข้าสินค้าจากเว็บเดิม (RECRUSS) herblinebloom.com

แยกเป็น 2 ส่วน:
  1) parse_*  : แปลง HTML เป็น dict (ไม่ต่อเน็ต, test ได้)
  2) import_* : ดึงหน้าเว็บ + บันทึกลงฐานข้อมูล (เรียกผ่าน Celery task เท่านั้น เพราะใช้เวลานาน)

เรียกซ้ำได้: สินค้าที่เคยนำเข้าแล้ว (legacy_id ตรงกัน) จะถูกอัปเดตแทนการสร้างใหม่
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import PurePosixPath
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

import requests
from bs4 import BeautifulSoup
from django.core.files.base import ContentFile
from django.db import transaction

from apps.catalog.models import Category, Product, ProductImage
from apps.core.services.text_service import clean_html, strip_emoji, unique_slug

logger = logging.getLogger(__name__)

LEGACY_BASE = "https://www.herblinebloom.com/"
LISTING_URL = LEGACY_BASE + "pro=nname=tht_shop&vtype=Product&nfile=show&vtemplate=&vform=&pphone=&pdesktop=&vrow=3&sqcate={cate}&yestmp=y"
PRODUCT_URL = LEGACY_BASE + "pro=nname=tht_shop&vtemplate=1&vform=&pphone=1&pdesktop=4&nfile=prodview&cateid={cate}&prodid={pid}&t=1"

# sqcate เดิม -> (slug ใหม่, ชื่อหมวด)
LEGACY_CATEGORIES: dict[int, tuple[str, str]] = {
    1: ("health", "ผลิตภัณฑ์เสริมสุขภาพ"),
    2: ("supplements", "ผลิตภัณฑ์เสริมอาหาร"),
    3: ("food-drink", "ผลิตภัณฑ์อาหารและเครื่องดื่ม"),
    4: ("oral-care", "ผลิตภัณฑ์ในช่องปาก"),
    5: ("external-use", "ผลิตภัณฑ์สำหรับภายนอก"),
    6: ("cleaning", "ผลิตภัณฑ์สำหรับทำความสะอาด"),
}

# รูปที่เป็นส่วนหัว/ท้ายเว็บ ไม่ใช่รูปสินค้า
_CHROME_IMAGES = ("2466376.jpg", "2466376111.png", "btnshop", "linebt1", "telbt11", "shop2.png")
_USER_AGENT = "HerblineMigration/1.0"
_REQUEST_DELAY = 0.5  # วินาที: ไม่ยิงเว็บเดิมถี่เกินไป


# ---------------------------------------------------------------------------
# Parse (ไม่ต่อเน็ต)
# ---------------------------------------------------------------------------
@dataclass
class ListingItem:
    legacy_id: int
    name: str
    price: Decimal
    compare_at_price: Decimal | None


@dataclass
class ProductPage:
    description_html: str = ""
    image_urls: list[str] = field(default_factory=list)
    registration_no: str = ""
    package_size: str = ""
    in_stock: bool = True


def _money(text: str) -> Decimal | None:
    m = re.search(r"฿\s*([\d,]+(?:\.\d+)?)", text)
    if not m:
        return None
    try:
        value = Decimal(m.group(1).replace(",", ""))
    except InvalidOperation:
        return None
    return value if value > 0 else None


def parse_listing(html: str) -> list[ListingItem]:
    """หน้ารายการสินค้าของหมวด -> [ListingItem]"""
    soup = BeautifulSoup(html, "html.parser")
    items: dict[int, ListingItem] = {}
    for a in soup.find_all("a", href=re.compile(r"prodid=\d+")):
        name = a.get_text(" ", strip=True)
        if not name:
            continue  # ลิงก์รูปภาพ (ไม่มีข้อความ)
        legacy_id = int(re.search(r"prodid=(\d+)", a["href"]).group(1))
        if legacy_id in items:
            continue
        price_node = a.find_next(string=re.compile("฿"))
        price = _money(str(price_node)) if price_node else None
        if price is None:
            logger.warning("ข้ามสินค้า %s: ไม่พบราคา", legacy_id)
            continue
        # ราคาก่อนลดอยู่ในกล่องเดียวกับราคาขาย เช่น " ฿650  ลด 10%"
        box = price_node.find_parent(class_="textbox")
        compare = None
        if box is not None:
            prices = re.findall(r"฿\s*[\d,]+(?:\.\d+)?", box.get_text(" "))
            if len(prices) > 1:
                compare = _money(prices[1])
        if compare is not None and compare <= price:
            compare = None
        items[legacy_id] = ListingItem(legacy_id, re.sub(r"\s+", " ", name), price, compare)
    return list(items.values())


def _absolute_url(src: str) -> str:
    """ทำ URL ให้สมบูรณ์และ encode ชื่อไฟล์ภาษาไทย"""
    url = urljoin(LEGACY_BASE, src)
    parts = urlsplit(url)
    return urlunsplit(parts._replace(path=quote(parts.path, safe="/%")))


def parse_product_page(html: str) -> ProductPage:
    soup = BeautifulSoup(html, "html.parser")
    page = ProductPage()

    seen: set[str] = set()
    for img in soup.find_all("img"):
        src = (img.get("src") or "").strip()
        if "/images/" not in src or any(c in src for c in _CHROME_IMAGES):
            continue
        url = _absolute_url(src)
        if url not in seen:
            seen.add(url)
            page.image_urls.append(url)

    # รายละเอียดอยู่ใน textbox ถัดจากหัวข้อ "รายละเอียดสินค้า"
    heading = soup.find(string=re.compile("รายละเอียดสินค้า"))
    box = heading.find_next("div", class_="textbox") if heading else None
    if box is not None:
        page.description_html = clean_html(box.decode_contents())
        text = box.get_text("\n")
        reg = re.search(r"(?:Reg\.?\s*no\.?|เลขทะเบียน(?:ที่)?)\s*[:/]?\s*(?:/?\s*Reg\.?\s*no\.?)?\s*([^\n]+)", text, re.I)
        if reg:
            page.registration_no = reg.group(1).strip(" :/")[:80]
        size = re.search(r"ขนาดบรรจุ\s*:?\s*([^\n]+)", text)
        if size:
            page.package_size = size.group(1).strip()[:120]

    status = soup.find(string=re.compile(r"สถานะ\s*:"))
    if status and "หมด" in status.parent.get_text():
        page.in_stock = False
    return page


# ---------------------------------------------------------------------------
# Fetch + Save (เรียกจาก Celery task)
# ---------------------------------------------------------------------------
def _session() -> requests.Session:
    s = requests.Session()
    s.headers["User-Agent"] = _USER_AGENT
    return s


def _get(session: requests.Session, url: str) -> requests.Response:
    time.sleep(_REQUEST_DELAY)
    resp = session.get(url, timeout=30)
    resp.raise_for_status()
    return resp


def _upsert_categories() -> dict[int, Category]:
    existing = {c.legacy_id: c for c in Category.objects.filter(legacy_id__in=LEGACY_CATEGORIES)}
    to_create = [
        Category(legacy_id=lid, slug=slug, name=name, sort_order=lid)
        for lid, (slug, name) in LEGACY_CATEGORIES.items()
        if lid not in existing
    ]
    Category.objects.bulk_create(to_create)
    return {c.legacy_id: c for c in Category.objects.filter(legacy_id__in=LEGACY_CATEGORIES)}


@dataclass
class ImportResult:
    created: int = 0
    updated: int = 0
    images: int = 0
    errors: list[str] = field(default_factory=list)


def import_legacy_catalog(*, category_ids: list[int] | None = None, with_images: bool = True) -> ImportResult:
    result = ImportResult()
    session = _session()
    categories = _upsert_categories()

    for cate in category_ids or list(LEGACY_CATEGORIES):
        category = categories[cate]
        try:
            listing = parse_listing(_get(session, LISTING_URL.format(cate=cate)).text)
        except requests.RequestException as exc:
            result.errors.append(f"หมวด {cate}: {exc}")
            continue

        # ดึงสินค้าที่มีอยู่แล้วครั้งเดียว (ไม่ query ทีละตัว)
        existing = Product.objects.in_bulk([i.legacy_id for i in listing], field_name="legacy_id")

        for order, item in enumerate(listing, start=1):
            try:
                detail = parse_product_page(_get(session, PRODUCT_URL.format(cate=cate, pid=item.legacy_id)).text)
            except requests.RequestException as exc:
                result.errors.append(f"สินค้า {item.legacy_id}: {exc}")
                continue
            product = existing.get(item.legacy_id)
            with transaction.atomic():
                product, created = _save_product(product, item, detail, category, order)
                if with_images and not product.image:
                    result.images += _save_images(session, product, detail.image_urls, result)
            result.created += created
            result.updated += not created

    logger.info("นำเข้าสินค้าเสร็จ: %s", result)
    return result


def _save_product(product, item: ListingItem, detail: ProductPage, category: Category, order: int):
    created = product is None
    if created:
        product = Product(
            legacy_id=item.legacy_id,
            slug=unique_slug(Product, item.name, fallback=f"p-{item.legacy_id}"),
        )
    product.category = category
    product.name = strip_emoji(item.name)
    product.price = item.price
    product.compare_at_price = item.compare_at_price
    product.description = detail.description_html
    product.registration_no = detail.registration_no
    product.package_size = detail.package_size
    product.sort_order = order
    product.track_stock = False
    product.stock = 0 if not detail.in_stock else product.stock
    product.save()
    return product, created


_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}


def _save_images(session, product: Product, urls: list[str], result: ImportResult) -> int:
    """รูปแรกที่โหลดสำเร็จเป็นรูปหลัก ที่เหลือเป็นแกลเลอรี (ล้างแกลเลอรีเก่าก่อน กันรูปซ้ำเมื่อรันซ้ำ)"""
    product.images.all().delete()
    saved = 0
    gallery: list[ProductImage] = []
    for n, url in enumerate(urls):
        ext = PurePosixPath(urlsplit(url).path).suffix.lower() or ".jpg"
        try:
            resp = _get(session, url)
        except requests.RequestException as exc:
            result.errors.append(f"รูป {url}: {exc}")
            continue
        # เว็บเดิมบางไฟล์ (เช่น .webp) ไม่ส่ง Content-Type มา จึงดูนามสกุลไฟล์ประกอบ
        content_type = resp.headers.get("Content-Type", "")
        if not (content_type.startswith("image/") or (not content_type and ext in _IMAGE_EXTS)):
            continue
        filename = f"{product.legacy_id}-{n + 1}{ext}"
        if not product.image:
            product.image.save(filename, ContentFile(resp.content), save=True)
        else:
            img = ProductImage(product=product, sort_order=n, alt=product.name)
            img.image.save(filename, ContentFile(resp.content), save=False)
            gallery.append(img)
        saved += 1
    ProductImage.objects.bulk_create(gallery)
    return saved
