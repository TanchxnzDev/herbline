"""การดึงเนื้อหาสำหรับหน้าร้าน (ดึงเฉพาะฟิลด์ที่ใช้แสดง)"""
from django.db.models import Count, Q, QuerySet

from apps.content.models import Article, Award, Page, ResearchDoc, ReviewCase, ReviewTag, Slide


def get_page(slug: str) -> Page | None:
    return Page.objects.filter(slug=slug, is_published=True).first()


def list_menu_pages() -> QuerySet[Page]:
    return Page.objects.filter(is_published=True, show_in_menu=True).only("title", "slug").order_by("sort_order", "id")


def list_articles() -> QuerySet[Article]:
    return Article.objects.published().only("title", "slug", "excerpt", "cover", "published_at")


def get_article(slug: str) -> Article | None:
    return Article.objects.published().filter(slug=slug).first()


def list_recent_articles(limit: int = 3, exclude_id: int | None = None) -> QuerySet[Article]:
    qs = list_articles()
    if exclude_id:
        qs = qs.exclude(pk=exclude_id)
    return qs[:limit]


def list_review_tags() -> QuerySet[ReviewTag]:
    """กลุ่มที่มีเคสเผยแพร่อย่างน้อย 1 เคส พร้อมจำนวน"""
    return (
        ReviewTag.objects.annotate(case_count=Count("cases", filter=Q(cases__is_published=True)))
        .filter(case_count__gt=0)
        .order_by("sort_order", "id")
    )


def list_review_cases(tag_slug: str | None = None) -> QuerySet[ReviewCase]:
    qs = ReviewCase.objects.filter(is_published=True).select_related("tag").only(
        "id", "title", "image", "body", "tag__name", "tag__slug"
    )
    if tag_slug:
        qs = qs.filter(tag__slug=tag_slug)
    return qs.order_by("sort_order", "-id")


def list_research_docs() -> QuerySet[ResearchDoc]:
    return ResearchDoc.objects.filter(is_published=True)


def list_awards() -> QuerySet[Award]:
    return Award.objects.filter(is_published=True)


def list_slides() -> QuerySet[Slide]:
    return Slide.objects.filter(is_active=True).only("title", "image", "link")
