from django.conf import settings
from django.core.exceptions import MiddlewareNotUsed


class NoIndexTestSiteMiddleware:
    """
    เว็บทดสอบ (SITE_IS_TEST): บอก search engine ไม่ให้เก็บ
    ใช้ header ไม่ใช้ Disallow ใน robots.txt เพราะถ้าห้ามอ่าน search engine จะไม่เห็นคำสั่ง noindex
    """

    def __init__(self, get_response):
        if not settings.SITE_IS_TEST:
            raise MiddlewareNotUsed
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response["X-Robots-Tag"] = "noindex, nofollow"
        return response
