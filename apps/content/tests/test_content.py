from django.test import TestCase
from django.urls import reverse

from apps.content.models import Article, Page, ReviewTag
from apps.content.services.legacy_import_service import extract_page_body
from apps.core.services.text_service import clean_html


class PageTests(TestCase):
    def test_page_and_404(self):
        Page.objects.create(slug="about", title="เกี่ยวกับเรา", body="<p>สวัสดี</p>")
        self.assertContains(self.client.get(reverse("content:page", args=["about"])), "สวัสดี")
        self.assertEqual(self.client.get(reverse("content:page", args=["none"])).status_code, 404)

    def test_unpublished_hidden(self):
        Page.objects.create(slug="draft", title="ร่าง", is_published=False)
        self.assertEqual(self.client.get(reverse("content:page", args=["draft"])).status_code, 404)

    def test_list_pages_render(self):
        Article.objects.create(title="ข่าว 1", slug="news-1")
        ReviewTag.objects.create(name="เบาหวาน", slug="diabetes")
        for name in ["content:articles", "content:reviews", "content:research", "content:awards", "content:contact"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        self.assertContains(self.client.get(reverse("content:article", args=["news-1"])), "ข่าว 1")


class SanitizeTests(TestCase):
    def test_clean_html_strips_scripts(self):
        dirty = '<p onclick="x()">ok<script>alert(1)</script><font color="red">t</font></p>'
        self.assertEqual(clean_html(dirty), "<p>okt</p>")

    def test_extract_page_body_skips_chrome(self):
        html = """
        <div class="textbox">CONTACT US ที่อยู่ ... ข้อความส่วนท้ายเว็บที่ยาวพอสมควร</div>
        <div class="textbox"><p>เนื้อหาหลักของหน้าที่ยาวพอจะถูกนำเข้ามาในระบบใหม่</p></div>
        <div class="textbox">สั้น</div>
        """
        body = extract_page_body(html)
        self.assertIn("เนื้อหาหลัก", body)
        self.assertNotIn("CONTACT US", body)
        self.assertNotIn("สั้น", body)


class EmojiTests(TestCase):
    def test_strip_emoji(self):
        from apps.core.services.text_service import strip_emoji

        self.assertEqual(strip_emoji("🚩งานวิจัย ✅ KERRA"), "งานวิจัย KERRA")
        self.assertEqual(clean_html("<p>ดี 👍</p>"), "<p>ดี </p>")
