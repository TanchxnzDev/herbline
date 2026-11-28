"""
นำเข้าเนื้อหาพร้อมไฟล์ (รูป / PDF) จากเว็บเดิม: เคสรีวิว, รางวัล, งานวิจัย, ข่าวสาร, รูปในหน้าเนื้อหา

ไฟล์บางส่วนของเว็บเดิมโฮสต์อยู่โดเมนอื่น (kerraherb.com, drpatrclinic.org)
ดาวน์โหลดเฉพาะโดเมนใน settings.LEGACY_IMPORT_HOSTS เท่านั้น:
  - รูปจากโดเมนที่ไม่อนุญาต -> ข้าม (ไม่ hotlink)
  - PDF จากโดเมนที่ไม่อนุญาต -> เก็บเป็นลิงก์ภายนอก (external_url)
เพิ่มโดเมนใน .env แล้วรันซ้ำได้ ข้อมูลเดิมจะถูกอัปเดต ไม่สร้างซ้ำ

ทุกฟังก์ชันในนี้เรียกจาก Celery task เท่านั้น (ดึงเว็บภายนอก ใช้เวลานาน)
"""
from __future__ import annotations

import hashlib
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import PurePosixPath
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

import requests
from bs4 import BeautifulSoup, Tag
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import transaction
from django.utils import timezone

from apps.content.models import Article, Award, Page, ResearchDoc, ReviewCase, ReviewTag
from apps.core.services.text_service import clean_html, strip_emoji

logger = logging.getLogger(__name__)

LEGACY_BASE = "https://www.herblinebloom.com/"
NEWS_INDEX = LEGACY_BASE + (
    "pro=nname=tht_autopage&nfile=pageindex&vtype=&vnpage=&vform=&vtemplate=1&pphone=&pdesktop=&sqcate=&sqcode="
    "&sqname=&sqdetail=&skeyword1=&skeyword2=&skeyword3=&qcate=&sortby=qnum&sorttype=desc&yestmp=&vrow=1&page={page}"
)
# รูปตกแต่ง / ไอคอนของเว็บเดิม ไม่ใช่เนื้อหา
_CHROME = re.compile(r"2466376|linebt|telbt|shop2|iconmenu|spacer|icons8|btnshop|/lio\d", re.I)
_SKIP_TEXT = ("CONTACT US", "เมนูหลัก", "Copyright", "สมัครสมาชิก", "เข้าสู่ระบบ", "Power By", "19/136-138")
_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}


# ---------------------------------------------------------------------------
# ตัวดาวน์โหลด
# ---------------------------------------------------------------------------
@dataclass
class Report:
    created: int = 0
    updated: int = 0
    files: int = 0
    skipped_hosts: dict[str, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "created": self.created, "updated": self.updated, "files": self.files,
            "skipped_hosts": self.skipped_hosts, "errors": self.errors[:30],
        }


class Downloader:
    def __init__(self, report: Report, delay: float = 0.4):
        self.report = report
        self.delay = delay
        self.allowed = {h.lower() for h in settings.LEGACY_IMPORT_HOSTS}
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "HerblineMigration/1.0"
        self._cache: dict[str, str | None] = {}  # url -> path ที่บันทึกแล้ว (กันโหลดรูปเดียวกันซ้ำ)

    @staticmethod
    def absolute(src: str) -> str:
        url = urljoin(LEGACY_BASE, src.strip())
        parts = urlsplit(url)
        return urlunsplit(parts._replace(path=quote(parts.path, safe="/%")))

    def is_allowed(self, url: str) -> bool:
        return (urlsplit(url).hostname or "").lower() in self.allowed

    def page(self, url: str) -> str | None:
        time.sleep(self.delay)
        try:
            resp = self.session.get(url, timeout=30)
            resp.raise_for_status()
        except requests.RequestException as exc:
            self.report.errors.append(f"{url}: {exc}")
            return None
        return resp.text

    def file(self, url: str, folder: str, *, kinds: tuple[str, ...] = ("image/",)) -> str | None:
        """ดาวน์โหลดไฟล์ไปไว้ใน media/<folder>/ คืน path ใน storage (ชื่อไฟล์จาก hash ของ URL จึงรันซ้ำได้)"""
        url = self.absolute(url)
        if url in self._cache:
            return self._cache[url]
        if not self.is_allowed(url):
            host = urlsplit(url).hostname or "?"
            self.report.skipped_hosts[host] = self.report.skipped_hosts.get(host, 0) + 1
            self._cache[url] = None
            return None
        ext = PurePosixPath(urlsplit(url).path).suffix.lower() or ".bin"
        name = f"{folder}/{hashlib.sha1(url.encode()).hexdigest()[:16]}{ext}"
        if default_storage.exists(name):
            self._cache[url] = name
            return name
        time.sleep(self.delay)
        try:
            resp = self.session.get(url, timeout=60)
            resp.raise_for_status()
        except requests.RequestException as exc:
            self.report.errors.append(f"{url}: {exc}")
            self._cache[url] = None
            return None
        ctype = resp.headers.get("Content-Type", "")
        ok = any(ctype.startswith(k) for k in kinds) or (not ctype and (ext in _IMAGE_EXTS or ext == ".pdf"))
        if not ok:
            self._cache[url] = None
            return None
        saved = default_storage.save(name, ContentFile(resp.content))
        self.report.files += 1
        self._cache[url] = saved
        return saved


def _img_src(img: Tag) -> str:
    return (img.get("src") or img.get("data-src") or "").strip()


def _content_images(soup: BeautifulSoup | Tag) -> list[str]:
    seen, out = set(), []
    for img in soup.find_all("img"):
        src = _img_src(img)
        if not src or _CHROME.search(src) or src in seen:
            continue
        seen.add(src)
        out.append(src)
    return out


def localize_html(html: str, dl: Downloader, folder: str) -> str:
    """ดาวน์โหลดรูปใน HTML มาเก็บเอง แล้วเปลี่ยน src; รูปจากโดเมนที่ไม่อนุญาตจะถูกตัดออก"""
    soup = BeautifulSoup(html, "html.parser")
    for img in soup.find_all("img"):
        src = _img_src(img)
        path = dl.file(src, folder) if src and not _CHROME.search(src) else None
        if path:
            img.attrs = {"src": default_storage.url(path), "alt": img.get("alt", ""), "loading": "lazy"}
        else:
            img.decompose()
    return clean_html(str(soup))


def gallery_html(paths: list[str]) -> str:
    if not paths:
        return ""
    figures = "".join(f'<figure><img src="{default_storage.url(p)}" alt="" loading="lazy"></figure>' for p in paths)
    return f'<div class="media-gallery">{figures}</div>'


# ---------------------------------------------------------------------------
# เคสรีวิว
# ---------------------------------------------------------------------------
def parse_reviews(html: str) -> list[tuple[str, str, list[str]]]:
    """คืน [(heading_id, ชื่อกลุ่ม, [src รูป...])] ตามลำดับในหน้า"""
    soup = BeautifulSoup(html, "html.parser")
    sections: list[tuple[str, str, list[str]]] = []
    for el in soup.find_all(["h2", "img"]):
        if el.name == "h2" and "section-heading" in (el.get("class") or []):
            sections.append((el.get("id") or str(len(sections) + 1), el.get_text(" ", strip=True), []))
        elif el.name == "img" and sections:
            src = _img_src(el)
            if src and not _CHROME.search(src) and src not in sections[-1][2]:
                sections[-1][2].append(src)
    return [s for s in sections if s[2]]


def import_reviews(dl: Downloader) -> None:
    html = dl.page(LEGACY_BASE + "Review.html")
    if html is None:
        return
    sections = parse_reviews(html)
    existing_tags = ReviewTag.objects.in_bulk(field_name="slug")
    existing_cases = {c.legacy_url: c for c in ReviewCase.objects.exclude(legacy_url="")}
    new_tags = [
        ReviewTag(slug=f"group-{hid}", name=name, sort_order=i)
        for i, (hid, name, _) in enumerate(sections, start=1)
        if f"group-{hid}" not in existing_tags
    ]
    ReviewTag.objects.bulk_create(new_tags)
    tags = ReviewTag.objects.in_bulk(field_name="slug")

    to_create: list[ReviewCase] = []
    order = 0
    for hid, _name, srcs in sections:
        tag = tags[f"group-{hid}"]
        for src in srcs:
            order += 1
            url = dl.absolute(src)
            if url in existing_cases:
                continue
            path = dl.file(url, "reviews")
            if not path:
                continue
            # ไม่ใช้ชื่อไฟล์เป็นหัวข้อ เพราะมีชื่อลูกค้าและโรค (ข้อมูลส่วนบุคคล)
            to_create.append(ReviewCase(tag=tag, image=path, legacy_url=url, sort_order=order))
    ReviewCase.objects.bulk_create(to_create)
    dl.report.created += len(to_create) + len(new_tags)


# ---------------------------------------------------------------------------
# งานวิจัย
# ---------------------------------------------------------------------------
def parse_research(html: str) -> list[tuple[str, str]]:
    """คืน [(ชื่องานวิจัย, url)]"""
    soup = BeautifulSoup(html, "html.parser")
    rows, seen = [], set()
    for a in soup.find_all("a", href=True):
        href = a["href"]
        label = a.get_text(" ", strip=True)
        if label not in ("PDF", "Copy Link") and not href.lower().endswith(".pdf"):
            continue
        box = a.find_parent("div", class_="textbox")
        if box is None:
            continue
        title = re.sub(r"\s+", " ", box.get_text(" ", strip=True))
        title = re.sub(r"(\s*(PDF|Copy Link))+\s*$", "", title).strip()
        key = (title, href)
        if title and key not in seen:
            seen.add(key)
            rows.append((strip_emoji(title)[:300], href))
    return rows


def import_research(dl: Downloader) -> None:
    html = dl.page(LEGACY_BASE + "research.html")
    if html is None:
        return
    existing = {d.legacy_url: d for d in ResearchDoc.objects.exclude(legacy_url="")}
    for order, (title, href) in enumerate(parse_research(html), start=1):
        url = dl.absolute(href)
        doc = existing.get(url) or ResearchDoc(legacy_url=url)
        created = doc.pk is None
        doc.title, doc.sort_order = title, order
        if not doc.file and url.lower().endswith(".pdf"):
            path = dl.file(url, "research", kinds=("application/pdf",))
            if path:
                doc.file.name = path
        if not doc.file:
            doc.external_url = url  # ยังไม่ได้โหลดไฟล์มา ใช้ลิงก์เดิมไปก่อน
        else:
            doc.external_url = ""
        doc.save()
        dl.report.created += created
        dl.report.updated += not created


# ---------------------------------------------------------------------------
# รางวัล
# ---------------------------------------------------------------------------
def parse_awards(html: str) -> list[dict]:
    """หัวข้อรางวัลคือ <b> ข้อความยาว; รูปที่ตามมาจนถึงหัวข้อถัดไปเป็นของรางวัลนั้น"""
    soup = BeautifulSoup(html, "html.parser")
    awards: list[dict] = []
    for el in soup.find_all(["b", "img"]):
        if el.name == "b":
            text = el.get_text(" ", strip=True)
            if len(text) < 12 or text.startswith("-") or any(m in text for m in _SKIP_TEXT) or "ผู้ผลิต" in text:
                continue
            box = el.find_parent("div", class_="textbox")
            detail = re.sub(r"\s+", " ", box.get_text(" ", strip=True)) if box else ""
            if any(m in detail for m in _SKIP_TEXT):
                continue  # กล่องส่วนท้ายเว็บ (ที่อยู่ / ติดต่อ)
            detail = detail.replace(text, "", 1)
            detail = re.sub(r"^(Award)?[\s\-]*", "", detail).strip()  # หัวหน้าเว็บ "Award -----"
            awards.append({"title": text, "detail": detail, "images": []})
        elif awards:
            src = _img_src(el)
            if src and not _CHROME.search(src) and src not in awards[-1]["images"]:
                awards[-1]["images"].append(src)
    return awards


def import_awards(dl: Downloader) -> None:
    html = dl.page(LEGACY_BASE + "Award.html")
    if html is None:
        return
    existing = {a.legacy_key: a for a in Award.objects.exclude(legacy_key="")}
    for order, item in enumerate(parse_awards(html), start=1):
        award = existing.get(item["title"]) or Award(legacy_key=item["title"])
        created = award.pk is None
        paths = [p for p in (dl.file(s, "awards") for s in item["images"]) if p]
        award.title = strip_emoji(item["title"])[:300]
        award.sort_order = order
        if paths and not award.image:
            award.image.name = paths[0]
        body = f"<p>{item['detail']}</p>" if item["detail"] else ""
        award.body = clean_html(body + gallery_html(paths[1:]))
        award.save()
        dl.report.created += created
        dl.report.updated += not created


# ---------------------------------------------------------------------------
# ข่าวสาร
# ---------------------------------------------------------------------------
def parse_news_index(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    items: dict[int, dict] = {}
    for a in soup.find_all("a", href=re.compile(r"/news\d+\.ap")):
        nid = int(re.search(r"news(\d+)", a["href"]).group(1))
        item = items.setdefault(nid, {"id": nid, "title": "", "date": None, "excerpt": "", "cover": ""})
        text = a.get_text(" ", strip=True)
        if text and text != "อ่านเพิ่มเติม" and not item["title"]:
            item["title"] = re.sub(r"\s+", " ", text)
            table = a.find_parent("table")
            if table:
                cells = [td.get_text(" ", strip=True) for td in table.find_all("td")]
                for c in cells:
                    if m := re.search(r"(\d{4}-\d{2}-\d{2})", c):
                        item["date"] = m.group(1)
                if len(cells) >= 3:
                    item["excerpt"] = cells[2]
        img = a.find("img")
        if img and not item["cover"]:
            item["cover"] = _img_src(img)
    return [i for i in items.values() if i["title"]]


def parse_news_body(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    body = soup.find("div", class_="chippro")
    return body.decode_contents() if body else ""


def import_news(dl: Downloader) -> None:
    items: dict[int, dict] = {}
    for page in range(1, 10):
        html = dl.page(NEWS_INDEX.format(page=page))
        found = parse_news_index(html or "")
        new = [i for i in found if i["id"] not in items]
        if not new:
            break
        items.update({i["id"]: i for i in new})

    existing = {a.legacy_id: a for a in Article.objects.filter(legacy_id__in=[str(i) for i in items])}
    for nid, item in sorted(items.items()):
        html = dl.page(f"{LEGACY_BASE}news{nid}.ap")
        if html is None:
            continue
        article = existing.get(str(nid)) or Article(legacy_id=str(nid), slug=f"news-{nid}")
        created = article.pk is None
        article.title = strip_emoji(item["title"])[:255]
        article.excerpt = strip_emoji(item["excerpt"])
        if item["date"]:
            article.published_at = timezone.make_aware(datetime.strptime(item["date"], "%Y-%m-%d"))
        article.body = localize_html(parse_news_body(html), dl, "articles/body")
        if item["cover"] and not article.cover:
            if path := dl.file(item["cover"], "articles"):
                article.cover.name = path
        with transaction.atomic():
            article.save()
        dl.report.created += created
        dl.report.updated += not created


# ---------------------------------------------------------------------------
# รูปในหน้าเนื้อหาคงที่
# ---------------------------------------------------------------------------
PAGE_SOURCES = {"about": "about.html", "factory": "Factory.html", "theory": "ทฤษฎีเวชศาสตร์สมุฎฐาน.html"}


def import_page_images(dl: Downloader) -> None:
    """รูปปก = รูปแรก, รูปที่เหลือต่อท้ายเนื้อหาเป็นแกลเลอรี (ข้ามหน้าที่มีแกลเลอรีแล้ว)"""
    pages = Page.objects.in_bulk(list(PAGE_SOURCES), field_name="slug")
    for slug, path in PAGE_SOURCES.items():
        page = pages.get(slug)
        if page is None or "media-gallery" in page.body:
            continue
        html = dl.page(LEGACY_BASE + path)
        if html is None:
            continue
        body = localize_html(page.body, dl, "pages")  # รูปที่อยู่ในเนื้อหาเดิม
        inline = set(re.findall(r'src="([^"]+)"', body))
        paths = [p for p in (dl.file(s, "pages") for s in _content_images(BeautifulSoup(html, "html.parser"))) if p]
        paths = [p for p in paths if default_storage.url(p) not in inline]
        if paths and not page.cover:
            page.cover.name = paths.pop(0)
        page.body = clean_html(body + gallery_html(paths))
        page.save(update_fields=["body", "cover", "updated_at"])
        dl.report.updated += 1


IMPORTERS = {
    "reviews": import_reviews,
    "research": import_research,
    "awards": import_awards,
    "news": import_news,
    "pages": import_page_images,
}


def run(parts: list[str] | None = None) -> dict:
    report = Report()
    dl = Downloader(report)
    for name in parts or list(IMPORTERS):
        try:
            IMPORTERS[name](dl)
        except Exception as exc:  # noqa: BLE001 - ส่วนหนึ่งพังไม่ควรหยุดส่วนอื่น
            logger.exception("นำเข้า %s ล้มเหลว", name)
            report.errors.append(f"{name}: {exc}")
    logger.info("นำเข้าสื่อจากเว็บเดิม: %s", report.as_dict())
    return report.as_dict()
