"""
ข้อมูลโครงสร้าง (schema.org JSON-LD) ให้ Google แสดงชื่อร้าน ราคา และสถานะสินค้าในผลค้นหา
"""
from django.conf import settings
from django.templatetags.static import static


def absolute(path: str) -> str:
    if not path or path.startswith(("http://", "https://")):
        return path
    return settings.SITE_URL.rstrip("/") + path


def organization(contact: dict) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "Organization",
        "name": settings.SITE_NAME,
        "url": absolute("/"),
        "logo": absolute(static("img/logo.png")),
        "telephone": contact["phones"][0],
        "email": contact["email"],
        "address": {"@type": "PostalAddress", "streetAddress": contact["address"], "addressCountry": "TH"},
    }


def product(p) -> dict:
    in_stock = (not p.track_stock) or p.stock > 0
    data = {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": p.name,
        "description": p.short_description or p.name,
        "url": absolute(p.get_absolute_url()),
        "brand": {"@type": "Brand", "name": settings.SITE_NAME},
        "offers": {
            "@type": "Offer",
            "url": absolute(p.get_absolute_url()),
            "priceCurrency": "THB",
            "price": f"{p.price:.2f}",  # ราคาปกติ (ราคาสมาชิกเห็นเฉพาะคนล็อกอิน ไม่ใส่)
            "availability": "https://schema.org/" + ("InStock" if in_stock else "OutOfStock"),
        },
    }
    if p.sku:
        data["sku"] = p.sku
    if p.image:
        data["image"] = [absolute(p.image.url)]
    return data


def article(a) -> dict:
    data = {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": a.title[:110],
        "datePublished": a.published_at.isoformat(),
        "dateModified": a.updated_at.isoformat(),
        "mainEntityOfPage": absolute(a.get_absolute_url()),
        "publisher": {"@type": "Organization", "name": settings.SITE_NAME,
                      "logo": {"@type": "ImageObject", "url": absolute(static("img/logo.png"))}},
    }
    if a.cover:
        data["image"] = [absolute(a.cover.url)]
    return data
