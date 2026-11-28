from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.urls import reverse

from apps.core.models import TimeStampedModel


class Category(TimeStampedModel):
    name = models.CharField("ชื่อหมวด", max_length=150)
    slug = models.SlugField("slug", max_length=80, unique=True)
    description = models.TextField("คำอธิบาย", blank=True)
    sort_order = models.PositiveIntegerField("ลำดับ", default=0)
    is_active = models.BooleanField("แสดงผล", default=True)
    # รหัสหมวดจากระบบเดิม (RECRUSS: sqcate) ใช้ตอนนำเข้าข้อมูล
    legacy_id = models.PositiveIntegerField(null=True, blank=True, unique=True)

    class Meta:
        verbose_name = "หมวดสินค้า"
        verbose_name_plural = "หมวดสินค้า"
        ordering = ["sort_order", "id"]

    def __str__(self) -> str:
        return self.name

    def get_absolute_url(self) -> str:
        return reverse("catalog:category", kwargs={"slug": self.slug})


class Product(TimeStampedModel):
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products", verbose_name="หมวด")
    sku = models.CharField("รหัสสินค้า", max_length=40, blank=True)
    name = models.CharField("ชื่อสินค้า", max_length=255)
    slug = models.SlugField("slug", max_length=120, unique=True)
    short_description = models.CharField("คำอธิบายสั้น", max_length=300, blank=True)
    description = models.TextField("รายละเอียด (HTML)", blank=True)
    registration_no = models.CharField("เลขทะเบียน", max_length=80, blank=True)
    package_size = models.CharField("ขนาดบรรจุ", max_length=120, blank=True)

    price = models.DecimalField("ราคาขาย", max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0"))])
    compare_at_price = models.DecimalField(
        "ราคาก่อนลด", max_digits=10, decimal_places=2, null=True, blank=True,
        help_text="ถ้ามากกว่าราคาขาย จะแสดงเป็นราคาขีดฆ่าและ % ส่วนลด",
    )
    member_price = models.DecimalField("ราคาสมาชิก", max_digits=10, decimal_places=2, null=True, blank=True)
    pv = models.DecimalField("PV", max_digits=10, decimal_places=2, default=Decimal("0"))

    stock = models.IntegerField("สต็อก", default=0)
    track_stock = models.BooleanField("ตัดสต็อก", default=False, help_text="ปิดไว้ = ขายได้ไม่จำกัด")
    low_stock_level = models.PositiveIntegerField(
        "แจ้งเตือนเมื่อเหลือ", default=5, help_text="เหลือเท่านี้หรือน้อยกว่า = ขึ้นในรายการใกล้หมดและส่งอีเมลแจ้ง",
    )

    image = models.ImageField("รูปหลัก", upload_to="products/", blank=True)
    is_active = models.BooleanField("เปิดขาย", default=True)
    is_featured = models.BooleanField("สินค้าแนะนำ", default=False)
    is_bestseller = models.BooleanField("สินค้าขายดี", default=False)
    sort_order = models.PositiveIntegerField("ลำดับ", default=0)

    legacy_id = models.BigIntegerField(null=True, blank=True, unique=True)  # prodid จากระบบเดิม

    class Meta:
        verbose_name = "สินค้า"
        verbose_name_plural = "สินค้า"
        ordering = ["sort_order", "id"]
        indexes = [
            models.Index(fields=["is_active", "category", "sort_order"]),
            models.Index(fields=["is_active", "is_featured"]),
            models.Index(fields=["is_active", "is_bestseller"]),
        ]

    def __str__(self) -> str:
        return self.name

    def get_absolute_url(self) -> str:
        return reverse("catalog:product", kwargs={"slug": self.slug})

    @property
    def is_on_sale(self) -> bool:
        return bool(self.compare_at_price and self.compare_at_price > self.price)

    @property
    def discount_percent(self) -> int:
        if not self.is_on_sale:
            return 0
        return round((1 - self.price / self.compare_at_price) * 100)

    @property
    def in_stock(self) -> bool:
        return not self.track_stock or self.stock > 0

    @property
    def is_low_stock(self) -> bool:
        return self.track_stock and self.stock <= self.low_stock_level


class ProductImage(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="images", verbose_name="สินค้า")
    image = models.ImageField("รูป", upload_to="products/gallery/")
    alt = models.CharField("คำอธิบายรูป", max_length=255, blank=True)
    sort_order = models.PositiveIntegerField("ลำดับ", default=0)

    class Meta:
        verbose_name = "รูปสินค้า"
        verbose_name_plural = "รูปสินค้า"
        ordering = ["sort_order", "id"]

    def __str__(self) -> str:
        return f"{self.product_id}:{self.image.name}"


class StockMovement(models.Model):
    """
    ทุกการเปลี่ยนจำนวนสต็อก 1 ครั้ง = 1 แถว (แก้/ลบไม่ได้ในระบบ)
    ใช้ตอบคำถาม "ของหายไปไหน" และเทียบกับยอดตรวจนับ
    Product.stock คือยอดปัจจุบัน ส่วน balance_after ของแถวล่าสุดต้องเท่ากันเสมอ
    """

    class Reason(models.TextChoices):
        SALE = "sale", "ขาย"
        CANCEL = "cancel", "คืนจากยกเลิกคำสั่งซื้อ"
        RECEIVE = "receive", "รับเข้า"
        WRITE_OFF = "write_off", "ตัดออก (เสียหาย/หมดอายุ/สูญหาย)"
        COUNT = "count", "ปรับตามยอดตรวจนับ"
        INITIAL = "initial", "ยอดตั้งต้น"

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="stock_movements", verbose_name="สินค้า")
    change = models.IntegerField("จำนวนที่เปลี่ยน")
    balance_after = models.IntegerField("คงเหลือหลังเปลี่ยน")
    reason = models.CharField("เหตุผล", max_length=20, choices=Reason.choices)
    # SET_NULL: ลบคำสั่งซื้อทดสอบได้ แต่ประวัติสต็อกยังอยู่ (เลขคำสั่งซื้อเก็บใน reference ด้วย)
    order = models.ForeignKey("orders.Order", on_delete=models.SET_NULL, null=True, blank=True,
                              related_name="stock_movements", verbose_name="คำสั่งซื้อ")
    reference = models.CharField("อ้างอิง", max_length=60, blank=True, help_text="เช่น เลขใบส่งของจากผู้ผลิต")
    note = models.CharField("หมายเหตุ", max_length=255, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+", verbose_name="ผู้ทำรายการ")
    created_at = models.DateTimeField("เวลา", auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "ความเคลื่อนไหวสต็อก"
        verbose_name_plural = "ความเคลื่อนไหวสต็อก"
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["product", "-created_at"]), models.Index(fields=["reason", "-created_at"])]

    def __str__(self) -> str:
        return f"{self.product_id} {self.change:+d} ({self.reason})"
