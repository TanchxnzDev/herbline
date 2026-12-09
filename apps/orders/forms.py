import re

from django import forms

from apps.core.selectors import address_selector
from apps.orders.models import Order


class CheckoutForm(forms.Form):
    full_name = forms.CharField(label="ชื่อ-นามสกุล", max_length=150)
    phone = forms.CharField(label="เบอร์โทรศัพท์", max_length=20)
    email = forms.EmailField(label="อีเมล", help_text="ใช้ส่งยืนยันคำสั่งซื้อ")
    address_line = forms.CharField(label="ที่อยู่", max_length=255, help_text="บ้านเลขที่ หมู่บ้าน ซอย ถนน")

    # มีข้อมูลที่อยู่ในระบบ -> เลือกจาก dropdown (subdistrict_id)
    # ไม่มี -> พิมพ์เอง (ช่องข้อความด้านล่าง)
    subdistrict_id = forms.IntegerField(required=False, widget=forms.HiddenInput)
    subdistrict = forms.CharField(label="ตำบล/แขวง", max_length=100, required=False)
    district = forms.CharField(label="อำเภอ/เขต", max_length=100, required=False)
    province = forms.CharField(label="จังหวัด", max_length=100, required=False)
    postcode = forms.CharField(label="รหัสไปรษณีย์", max_length=5, required=False)

    note = forms.CharField(label="หมายเหตุถึงร้าน", required=False, widget=forms.Textarea(attrs={"rows": 2}))
    payment_method = forms.ChoiceField(
        label="วิธีชำระเงิน", choices=Order.PaymentMethod.choices, widget=forms.RadioSelect,
        initial=Order.PaymentMethod.PROMPTPAY,
    )

    def __init__(self, *args, card_enabled: bool = False, cod_enabled: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        hidden = set()
        if not card_enabled:
            hidden.add(Order.PaymentMethod.CARD)
        if not cod_enabled:
            hidden.add(Order.PaymentMethod.COD)
        self.fields["payment_method"].choices = [c for c in Order.PaymentMethod.choices if c[0] not in hidden]

    def clean_phone(self):
        digits = re.sub(r"\D", "", self.cleaned_data["phone"])
        if not re.fullmatch(r"0\d{8,9}", digits):
            raise forms.ValidationError("กรุณากรอกเบอร์โทรศัพท์ 9-10 หลัก ขึ้นต้นด้วย 0")
        return digits

    def clean(self):
        data = super().clean()
        sub_id = data.get("subdistrict_id")
        if sub_id:
            # ใช้ชื่อจากฐานข้อมูล (เชื่อถือได้กว่าค่าที่ส่งมาจาก browser)
            sub = address_selector.resolve_subdistrict(sub_id)
            if sub is None:
                raise forms.ValidationError("กรุณาเลือกตำบลใหม่อีกครั้ง")
            data["subdistrict"] = sub.name_th
            data["district"] = sub.district.name_th
            data["province"] = sub.district.province.name_th
            data["postcode"] = data.get("postcode") or sub.postcode
        for name in ("subdistrict", "district", "province"):
            if not data.get(name):
                self.add_error(name if not sub_id else None, "กรุณากรอกที่อยู่ให้ครบ")
                break
        postcode = data.get("postcode") or ""
        if not re.fullmatch(r"\d{5}", postcode):
            self.add_error("postcode", "รหัสไปรษณีย์ 5 หลัก")
        return data
