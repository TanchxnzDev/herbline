from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.auth.password_validation import validate_password

from apps.billing.models import CompanyProfile
from apps.catalog.models import Product
from apps.content.models import Article, Award, Page, ResearchDoc, ReviewCase
from apps.orders.models import Order

User = get_user_model()

HTML_HELP = "พิมพ์เป็นย่อหน้าได้เลย หรือใช้ HTML พื้นฐาน เช่น <p> <strong> <ul><li> <h3> (ระบบจะตัดโค้ดที่ไม่ปลอดภัยออก)"


class BootstrapMixin:
    """ใส่ class ของ Bootstrap ให้ทุก widget อัตโนมัติ"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            w = field.widget
            if isinstance(w, (forms.CheckboxInput,)):
                w.attrs.setdefault("class", "form-check-input")
            elif isinstance(w, (forms.Select, forms.SelectMultiple)):
                w.attrs.setdefault("class", "form-select")
            elif isinstance(w, forms.CheckboxSelectMultiple):
                continue
            else:
                w.attrs.setdefault("class", "form-control")


class ProductForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Product
        fields = [
            "name", "category", "sku", "short_description", "description", "registration_no", "package_size",
            "price", "compare_at_price", "member_price", "pv", "stock", "track_stock", "low_stock_level", "image",
            "is_active", "is_featured", "is_bestseller", "sort_order", "slug",
        ]
        widgets = {"description": forms.Textarea(attrs={"rows": 10})}
        help_texts = {
            "description": HTML_HELP,
            "slug": "ส่วนท้ายของลิงก์สินค้า (ภาษาอังกฤษ) เว้นว่างได้ ระบบตั้งให้",
            "pv": "คะแนนสำหรับแผน Affiliate ต่อ 1 ชิ้น",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["slug"].required = False
        self.fields["low_stock_level"].required = False
        if self.instance.pk:
            # สินค้าที่มีอยู่แล้ว: เปลี่ยนยอดได้ทางการ์ดสต็อกเท่านั้น (ต้องมีเหตุผล + เก็บประวัติ)
            del self.fields["stock"]
        else:
            self.fields["stock"].label = "สต็อกตั้งต้น"
            self.fields["stock"].min_value = 0

    def clean_low_stock_level(self):
        value = self.cleaned_data.get("low_stock_level")
        if value is None:
            return self.instance.low_stock_level if self.instance.pk else Product._meta.get_field("low_stock_level").default
        return value


class StockAdjustForm(BootstrapMixin, forms.Form):
    """ปรับสต็อกจากหน้าแก้สินค้า"""

    MODES = [
        ("receive", "รับเข้า (+)"),
        ("write_off", "ตัดออก เสียหาย/หมดอายุ/สูญหาย (-)"),
        ("count", "ตั้งยอดตามที่นับได้"),
    ]
    mode = forms.ChoiceField(label="ทำรายการ", choices=MODES)
    quantity = forms.IntegerField(label="จำนวน", min_value=0, help_text="ตั้งยอดตามที่นับได้ = ใส่จำนวนที่นับได้จริง")
    reference = forms.CharField(label="อ้างอิง", max_length=60, required=False)
    note = forms.CharField(label="เหตุผล / หมายเหตุ", max_length=255, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # การ์ดสต็อกอยู่ในฟอร์มหลักของหน้าแก้สินค้า: ผูกช่องกับฟอร์มแยกด้วย attribute form=
        for field in self.fields.values():
            field.widget.attrs.update({"form": "stock-adjust", "aria-label": field.label})
        self.fields["quantity"].widget.attrs["placeholder"] = "จำนวน"
        self.fields["reference"].widget.attrs["placeholder"] = "อ้างอิง (ถ้ามี)"
        self.fields["note"].widget.attrs["placeholder"] = "เหตุผล / หมายเหตุ"

    def clean(self):
        data = super().clean()
        mode, qty = data.get("mode"), data.get("quantity")
        if mode in ("receive", "write_off") and qty == 0:
            self.add_error("quantity", "ต้องมากกว่า 0")
        if mode in ("write_off", "count") and not data.get("note", "").strip():
            self.add_error("note", "กรุณาระบุเหตุผล (เก็บเป็นหลักฐาน)")
        return data


class StockReceiveRowForm(forms.Form):
    """1 แถวในหน้ารับสินค้าเข้า เว้นว่างทั้งแถวได้"""

    product = forms.TypedChoiceField(coerce=int, required=False, empty_value=None,
                                     widget=forms.Select(attrs={"class": "form-select", "aria-label": "สินค้า"}))
    quantity = forms.IntegerField(min_value=1, required=False, widget=forms.NumberInput(
        attrs={"class": "form-control text-end", "inputmode": "numeric", "aria-label": "จำนวนรับเข้า"}))

    def __init__(self, *args, product_choices=(), **kwargs):
        super().__init__(*args, **kwargs)
        # choices ส่งเข้ามาจาก view (query ครั้งเดียว) ไม่ให้แต่ละแถว query เอง
        self.fields["product"].choices = [("", "เลือกสินค้า"), *product_choices]

    def clean(self):
        data = super().clean()
        if bool(data.get("product")) != bool(data.get("quantity")):
            raise forms.ValidationError("ใส่ทั้งสินค้าและจำนวน")
        return data


StockReceiveFormSet = forms.formset_factory(StockReceiveRowForm, extra=8, max_num=30)


class StockReceiveForm(BootstrapMixin, forms.Form):
    reference = forms.CharField(label="อ้างอิง", max_length=60, required=False, help_text="เช่น เลขใบส่งของจากโรงงาน")
    note = forms.CharField(label="หมายเหตุ", max_length=255, required=False)


class OrderTrackingForm(BootstrapMixin, forms.Form):
    CARRIERS = ["Kerry Express", "Flash Express", "ไปรษณีย์ไทย (EMS)", "J&T Express", "Best Express", "อื่น ๆ"]
    carrier = forms.ChoiceField(label="ขนส่ง", choices=[(c, c) for c in CARRIERS])
    tracking_number = forms.CharField(label="เลขพัสดุ", max_length=50)
    notify = forms.BooleanField(label="ส่งอีเมลแจ้งลูกค้า", required=False, initial=True)


class OrderStatusForm(BootstrapMixin, forms.Form):
    status = forms.ChoiceField(label="เปลี่ยนสถานะเป็น", choices=Order.Status.choices)
    note = forms.CharField(label="หมายเหตุ (บันทึกภายใน)", required=False, max_length=200)


class ArticleForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Article
        fields = ["title", "slug", "excerpt", "body", "cover", "published_at", "is_published"]
        widgets = {
            "body": forms.Textarea(attrs={"rows": 14}),
            "excerpt": forms.Textarea(attrs={"rows": 2}),
            "published_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
        }
        help_texts = {"body": HTML_HELP}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["slug"].required = False


class PageForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Page
        fields = ["title", "slug", "eyebrow", "lead", "body", "cover", "meta_description", "is_published", "sort_order"]
        widgets = {"body": forms.Textarea(attrs={"rows": 16}), "lead": forms.Textarea(attrs={"rows": 2})}
        help_texts = {"body": HTML_HELP}


class ReviewCaseForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = ReviewCase
        fields = ["tag", "title", "image", "body", "is_published", "sort_order"]
        widgets = {"body": forms.Textarea(attrs={"rows": 3})}


class ResearchDocForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = ResearchDoc
        fields = ["title", "description", "file", "external_url", "is_published", "sort_order"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}


class AwardForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Award
        fields = ["title", "awarded_on", "image", "body", "is_published", "sort_order"]
        widgets = {"body": forms.Textarea(attrs={"rows": 5}), "awarded_on": forms.DateInput(attrs={"type": "date"})}
        help_texts = {"body": HTML_HELP}


class StaffUserForm(BootstrapMixin, forms.ModelForm):
    groups = forms.ModelMultipleChoiceField(
        label="บทบาท", queryset=Group.objects.order_by("name"), required=False,
        widget=forms.CheckboxSelectMultiple(attrs={"class": "form-check-input"}),
    )
    password = forms.CharField(
        label="รหัสผ่าน", widget=forms.PasswordInput, required=False,
        help_text="เว้นว่างถ้าไม่ต้องการเปลี่ยน (พนักงานใหม่ต้องกรอก)",
    )

    class Meta:
        model = User
        fields = ["username", "first_name", "last_name", "email", "is_active", "groups"]
        labels = {"username": "ชื่อผู้ใช้", "is_active": "เปิดใช้งาน"}

    def clean_password(self):
        pw = self.cleaned_data.get("password")
        if not self.instance.pk and not pw:
            raise forms.ValidationError("กรุณาตั้งรหัสผ่าน")
        if pw:
            validate_password(pw, self.instance)
        return pw


class TaxInvoiceForm(BootstrapMixin, forms.Form):
    """ข้อมูลผู้ซื้อสำหรับใบกำกับภาษีเต็มรูป (ลูกค้าแจ้งทาง LINE/โทร แล้วพนักงานกรอก)"""

    name = forms.CharField(label="ชื่อผู้ซื้อ / บริษัท", max_length=255)
    tax_id = forms.CharField(label="เลขประจำตัวผู้เสียภาษี", max_length=17)
    branch = forms.CharField(label="สาขา", max_length=100, initial="สำนักงานใหญ่")
    address = forms.CharField(label="ที่อยู่", widget=forms.Textarea(attrs={"rows": 3}))


class CompanyProfileForm(BootstrapMixin, forms.Form):
    legal_name = forms.CharField(label="ชื่อนิติบุคคล / ผู้ประกอบการ", max_length=255)
    tax_id = forms.RegexField(label="เลขประจำตัวผู้เสียภาษี", regex=r"^\d{13}$", required=False,
                              error_messages={"invalid": "ต้องเป็นตัวเลข 13 หลัก"})
    branch = forms.CharField(label="สาขา", max_length=100)
    address = forms.CharField(label="ที่อยู่", widget=forms.Textarea(attrs={"rows": 3}))
    phone = forms.CharField(label="โทรศัพท์", max_length=100, required=False)
    email = forms.EmailField(label="อีเมล", required=False)
    vat_registered = forms.BooleanField(label="จดทะเบียนภาษีมูลค่าเพิ่ม (VAT)", required=False)
    vat_rate = forms.DecimalField(label="อัตรา VAT (%)", max_digits=4, decimal_places=2, min_value=0, max_value=30)
    auto_document = forms.ChoiceField(
        label="เอกสารที่ออกอัตโนมัติเมื่อชำระเงิน", choices=CompanyProfile.AutoDocument.choices,
        help_text="ใบกำกับภาษีเต็มรูปออกให้เฉพาะลูกค้าที่ขอ จากหน้าคำสั่งซื้อ",
    )

    def clean(self):
        data = super().clean()
        if data.get("vat_registered") and not data.get("tax_id"):
            self.add_error("tax_id", "ผู้จด VAT ต้องมีเลขประจำตัวผู้เสียภาษี")
        return data
