from django.conf import settings

SITE_CONTACT = {
    "address": "19/136-138 หมู่บ้านชวนชื่นโมดัส เซนโทร เมืองทองธานี ต.คลองเกลือ อ.ปากเกร็ด จ.นนทบุรี",
    "phones": ["061-054-4999", "061-051-4555"],
    "email": "easternherb22@gmail.com",
    "line_id": "@doctorpat1",
}


def site(request):
    """ค่าที่ทุก template ใช้ (ชื่อร้าน, ข้อมูลติดต่อ)"""
    return {
        "SITE_NAME": settings.SITE_NAME,
        "SITE_URL": settings.SITE_URL.rstrip("/"),
        "SITE_CONTACT": SITE_CONTACT,
        "SITE_IS_TEST": settings.SITE_IS_TEST,
        "AFFILIATE_INCOME_ENABLED": settings.AFFILIATE_INCOME_ENABLED,
    }
