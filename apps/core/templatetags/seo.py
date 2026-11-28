import json

from django import template
from django.utils.safestring import mark_safe

from apps.core.services import seo_service

register = template.Library()

# ข้อความจากฐานข้อมูลอาจมี </script> ให้แปลง < > & เป็นรหัส unicode ก่อนใส่ในแท็ก script
_ESCAPES = {ord(ch): "\\u%04x" % ord(ch) for ch in "<>&"}


def _script(data: dict) -> str:
    body = json.dumps(data, ensure_ascii=False).translate(_ESCAPES)
    return mark_safe(f'<script type="application/ld+json">{body}</script>')


@register.simple_tag(takes_context=True)
def jsonld_organization(context):
    return _script(seo_service.organization(context["SITE_CONTACT"]))


@register.simple_tag
def jsonld_product(product):
    return _script(seo_service.product(product))


@register.simple_tag
def jsonld_article(article):
    return _script(seo_service.article(article))
