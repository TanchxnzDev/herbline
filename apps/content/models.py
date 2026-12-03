from django.db import models
from django.urls import reverse
from django.utils import timezone

from apps.core.models import TimeStampedModel


class Page(TimeStampedModel):
    """หน้าเนื้อหาคงที่ เช่น เกี่ยวกับเรา, โรงงาน, ทฤษฎีเวชศาสตร์สมุฏฐาน"""

    title = models.CharField("หัวข้อ", max_length=200)
    slug = models.SlugField("slug", max_length=80, unique=True)
    eyebrow = models.CharField("ข้อความเล็กเหนือหัวข้อ", max_length=80, blank=True)
    lead = models.TextField("คำโปรย", blank=True)
    body = models.TextField("เนื้อหา (HTML)", blank=True)
    cover = models.ImageField("รูปปก", upload_to="pages/", blank=True)
    meta_description = models.CharField("คำอธิบายสำหรับ Google", max_length=300, blank=True)
    show_in_menu = models.BooleanField("แสดงในเมนู", default=True)
    sort_order = models.PositiveIntegerField("ลำดับ", default=0)
    is_published = models.BooleanField("เผยแพร่", default=True)

    class Meta:
        verbose_name = "หน้าเว็บ"
        verbose_name_plural = "หน้าเว็บ"
        ordering = ["sort_order", "id"]

    def __str__(self) -> str:
        return self.title

    def get_absolute_url(self) -> str:
        return reverse("content:page", kwargs={"slug": self.slug})


class PublishedQuerySet(models.QuerySet):
    def published(self):
        return self.filter(is_published=True, published_at__lte=timezone.now())


class Article(TimeStampedModel):
    """ข่าวสาร / บทความ"""

    title = models.CharField("หัวข้อ", max_length=255)
    slug = models.SlugField("slug", max_length=120, unique=True)
    excerpt = models.TextField("เกริ่นนำ", blank=True)
    body = models.TextField("เนื้อหา (HTML)", blank=True)
    cover = models.ImageField("รูปปก", upload_to="articles/", blank=True)
    published_at = models.DateTimeField("วันที่เผยแพร่", default=timezone.now, db_index=True)
    is_published = models.BooleanField("เผยแพร่", default=True)
    legacy_id = models.CharField(max_length=40, blank=True, db_index=True)

    objects = PublishedQuerySet.as_manager()

    class Meta:
        verbose_name = "ข่าวสาร"
        verbose_name_plural = "ข่าวสาร"
        ordering = ["-published_at", "-id"]

    def __str__(self) -> str:
        return self.title

    def get_absolute_url(self) -> str:
        return reverse("content:article", kwargs={"slug": self.slug})


class ReviewTag(models.Model):
    """กลุ่มอาการของเคสรีวิว เช่น เบาหวาน, ความดันโลหิต"""

    name = models.CharField("ชื่อ", max_length=100)
    slug = models.SlugField("slug", max_length=80, unique=True)
    sort_order = models.PositiveIntegerField("ลำดับ", default=0)

    class Meta:
        verbose_name = "กลุ่มเคสรีวิว"
        verbose_name_plural = "กลุ่มเคสรีวิว"
        ordering = ["sort_order", "id"]

    def __str__(self) -> str:
        return self.name


class ReviewCase(TimeStampedModel):
    tag = models.ForeignKey(ReviewTag, on_delete=models.PROTECT, related_name="cases", verbose_name="กลุ่ม")
    title = models.CharField("หัวข้อ", max_length=255, blank=True)
    image = models.ImageField("รูป", upload_to="reviews/")
    body = models.TextField("รายละเอียด", blank=True)
    sort_order = models.PositiveIntegerField("ลำดับ", default=0)
    is_published = models.BooleanField("เผยแพร่", default=True)
    legacy_url = models.CharField(max_length=1000, blank=True, db_index=True)

    class Meta:
        verbose_name = "เคสรีวิว"
        verbose_name_plural = "เคสรีวิว"
        ordering = ["sort_order", "-id"]
        indexes = [models.Index(fields=["is_published", "tag"])]

    def __str__(self) -> str:
        return self.title or f"เคส #{self.pk}"


class ResearchDoc(TimeStampedModel):
    title = models.CharField("ชื่องานวิจัย", max_length=300)
    description = models.TextField("คำอธิบาย", blank=True)
    file = models.FileField("ไฟล์ PDF", upload_to="research/", blank=True)
    external_url = models.URLField("ลิงก์ภายนอก", max_length=500, blank=True)
    sort_order = models.PositiveIntegerField("ลำดับ", default=0)
    is_published = models.BooleanField("เผยแพร่", default=True)
    legacy_url = models.CharField(max_length=1000, blank=True, db_index=True)

    class Meta:
        verbose_name = "งานวิจัย"
        verbose_name_plural = "งานวิจัย"
        ordering = ["sort_order", "id"]

    def __str__(self) -> str:
        return self.title


class Award(TimeStampedModel):
    title = models.CharField("ชื่อรางวัล", max_length=300)
    body = models.TextField("รายละเอียด (HTML)", blank=True)
    image = models.ImageField("รูป", upload_to="awards/", blank=True)
    awarded_on = models.DateField("วันที่ได้รับ", null=True, blank=True)
    sort_order = models.PositiveIntegerField("ลำดับ", default=0)
    is_published = models.BooleanField("เผยแพร่", default=True)
    legacy_key = models.CharField(max_length=300, blank=True, db_index=True)

    class Meta:
        verbose_name = "รางวัล"
        verbose_name_plural = "รางวัล"
        ordering = ["sort_order", "-awarded_on", "id"]

    def __str__(self) -> str:
        return self.title


class Slide(TimeStampedModel):
    """แบนเนอร์หน้าแรก"""

    title = models.CharField("หัวข้อ", max_length=200, blank=True)
    image = models.ImageField("รูป", upload_to="slides/")
    link = models.CharField("ลิงก์เมื่อกด", max_length=300, blank=True)
    sort_order = models.PositiveIntegerField("ลำดับ", default=0)
    is_active = models.BooleanField("แสดงผล", default=True)

    class Meta:
        verbose_name = "แบนเนอร์"
        verbose_name_plural = "แบนเนอร์"
        ordering = ["sort_order", "id"]

    def __str__(self) -> str:
        return self.title or f"แบนเนอร์ #{self.pk}"
