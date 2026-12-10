from django.utils.functional import SimpleLazyObject

from apps.catalog.selectors import product_selector


def nav(request):
    """
    หมวดสำหรับหัวเว็บหน้าร้าน แบบ lazy: หน้าที่ไม่ได้ใช้ (หลังบ้าน, อีเมล) ไม่ต้องดึง
    """
    menu = SimpleLazyObject(product_selector.nav_menu)
    return {
        "nav_categories": SimpleLazyObject(lambda: menu["categories"]),
        "nav_product_total": SimpleLazyObject(lambda: menu["product_total"]),
    }
