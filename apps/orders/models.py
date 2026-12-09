import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.urls import reverse

from apps.catalog.models import Product
from apps.core.models import TimeStampedModel


# ---------------------------------------------------------------------------
# ตะกร้าสินค้า (ผูกกับ session สำหรับลูกค้าทั่วไป หรือ user เมื่อเข้าสู่ระบบ)
# ---------------------------------------------------------------------------
class Cart(TimeStampedModel):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name="carts"
    )

    class Meta:
        verbose_name = "ตะกร้าสินค้า"
        verbose_name_plural = "ตะกร้าสินค้า"

    def __str__(self) -> str:
        return f"Cart #{self.pk}"


class CartItem(models.Model):
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="+")
    quantity = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["cart", "product"], name="uniq_cart_product")]
        ordering = ["added_at", "id"]

    def __str__(self) -> str:
        return f"{self.product_id} x {self.quantity}"


# ---------------------------------------------------------------------------
# คำสั่งซื้อ
# ---------------------------------------------------------------------------
class Order(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING_PAYMENT = "pending_payment", "รอชำระเงิน"
        PAID = "paid", "ชำระเงินแล้ว"
        PREPARING = "preparing", "กำลังเตรียมสินค้า"
        SHIPPED = "shipped", "จัดส่งแล้ว"
        COMPLETED = "completed", "สำเร็จ"
        CANCELLED = "cancelled", "ยกเลิก"

    class PaymentMethod(models.TextChoices):
        PROMPTPAY = "promptpay", "QR PromptPay"
        CARD = "card", "บัตรเครดิต / เดบิต"
        COD = "cod", "เก็บเงินปลายทาง"

    # ใช้ public_id ใน URL แทนเลขลำดับ (เดาเลขคำสั่งซื้อคนอื่นไม่ได้)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    number = models.CharField("เลขที่คำสั่งซื้อ", max_length=20, unique=True, blank=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="orders"
    )
    status = models.CharField("สถานะ", max_length=20, choices=Status.choices, default=Status.PENDING_PAYMENT, db_index=True)
    payment_method = models.CharField("วิธีชำระเงิน", max_length=20, choices=PaymentMethod.choices)

    # ข้อมูลผู้รับ (เก็บเป็นข้อความ ณ เวลาสั่งซื้อ แก้ที่อยู่ในโปรไฟล์ทีหลังไม่กระทบคำสั่งซื้อเก่า)
    full_name = models.CharField("ชื่อ-นามสกุล", max_length=150)
    phone = models.CharField("เบอร์โทรศัพท์", max_length=20)
    email = models.EmailField("อีเมล")
    address_line = models.CharField("ที่อยู่", max_length=255)
    subdistrict = models.CharField("ตำบล/แขวง", max_length=100)
    district = models.CharField("อำเภอ/เขต", max_length=100)
    province = models.CharField("จังหวัด", max_length=100)
    postcode = models.CharField("รหัสไปรษณีย์", max_length=5)
    note = models.TextField("หมายเหตุ", blank=True)

    subtotal = models.DecimalField("ราคาสินค้า", max_digits=12, decimal_places=2, default=Decimal("0"))
    shipping_fee = models.DecimalField("ค่าจัดส่ง", max_digits=10, decimal_places=2, default=Decimal("0"))
    total = models.DecimalField("ยอดรวม", max_digits=12, decimal_places=2, default=Decimal("0"))
    total_pv = models.DecimalField("PV รวม", max_digits=12, decimal_places=2, default=Decimal("0"))

    # ผู้แนะนำจากลิงก์ Affiliate (ใช้ในเฟส 3/5)
    referrer_code = models.CharField("รหัสผู้แนะนำ", max_length=30, blank=True, db_index=True)

    paid_at = models.DateTimeField("ชำระเงินเมื่อ", null=True, blank=True)
    tracking_number = models.CharField("เลขพัสดุ", max_length=50, blank=True)
    carrier = models.CharField("ขนส่ง", max_length=50, blank=True)

    class Meta:
        verbose_name = "คำสั่งซื้อ"
        verbose_name_plural = "คำสั่งซื้อ"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "-created_at"])]

    def __str__(self) -> str:
        return self.number or f"Order #{self.pk}"

    def get_absolute_url(self) -> str:
        return reverse("orders:detail", kwargs={"public_id": self.public_id})

    @property
    def is_payable(self) -> bool:
        return self.status == self.Status.PENDING_PAYMENT

    @property
    def is_cod(self) -> bool:
        return self.payment_method == self.PaymentMethod.COD

    @property
    def full_address(self) -> str:
        return f"{self.address_line} ต.{self.subdistrict} อ.{self.district} จ.{self.province} {self.postcode}"


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, null=True, on_delete=models.SET_NULL, related_name="order_items")
    # ข้อมูล ณ เวลาซื้อ (แก้ราคาสินค้าทีหลัง ยอดเก่าไม่เปลี่ยน)
    product_name = models.CharField(max_length=255)
    sku = models.CharField(max_length=40, blank=True)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    unit_pv = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    quantity = models.PositiveIntegerField()
    line_total = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return f"{self.product_name} x {self.quantity}"


class Payment(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "pending", "รอดำเนินการ"
        AWAITING = "awaiting", "รอลูกค้าชำระ"
        SUCCESSFUL = "successful", "สำเร็จ"
        FAILED = "failed", "ไม่สำเร็จ"
        EXPIRED = "expired", "หมดอายุ"

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="payments")
    gateway = models.CharField(max_length=20)  # omise / mock
    method = models.CharField(max_length=20, choices=Order.PaymentMethod.choices)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    charge_id = models.CharField(max_length=100, blank=True, db_index=True)
    # QR ดาวน์โหลดมาเก็บเอง (ไม่โหลดรูปจากเว็บผู้ให้บริการตอนแสดงผล)
    qr_image = models.FileField(upload_to="payments/qr/", blank=True)
    authorize_uri = models.URLField(max_length=500, blank=True)  # บัตรที่ต้องยืนยัน 3-D Secure
    expires_at = models.DateTimeField(null=True, blank=True)
    failure_message = models.CharField(max_length=255, blank=True)
    raw = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.gateway}:{self.charge_id or self.pk}"
