"""ล้าง cache เมนูหมวดบนหัวเว็บเมื่อหมวดหรือสินค้าเปลี่ยน (จำนวนสินค้าในเมนูจะได้ตรง)"""
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from apps.catalog.models import Category, Product
from apps.catalog.selectors.product_selector import clear_nav_menu_cache


@receiver([post_save, post_delete], sender=Category)
@receiver([post_save, post_delete], sender=Product)
def _clear_nav_cache(sender, **kwargs):
    clear_nav_menu_cache()
