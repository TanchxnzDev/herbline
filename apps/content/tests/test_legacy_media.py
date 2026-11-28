from pathlib import Path

from django.test import SimpleTestCase, override_settings

from apps.content.services import legacy_media_import_service as svc

FIX = Path(__file__).parent / "fixtures"


def read(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8", errors="replace")


class ParserTests(SimpleTestCase):
    def test_reviews_grouped_by_heading(self):
        sections = svc.parse_reviews(read("legacy_reviews.html"))
        names = [name for _, name, _ in sections]
        self.assertIn("เบาหวาน", names)
        self.assertGreater(sum(len(imgs) for *_, imgs in sections), 100)
        # ไม่มีรูปตกแต่งของเว็บปนมา
        self.assertFalse(any("2466376" in src for *_, imgs in sections for src in imgs))

    def test_research_titles(self):
        rows = svc.parse_research(read("legacy_research.html"))
        self.assertEqual(len(rows), 22)
        self.assertEqual(rows[0][0], "รวมเล่มงานวิจัย เคอร่า")
        self.assertTrue(all(not t.endswith("PDF") for t, _ in rows))

    def test_awards_skip_header_and_footer(self):
        awards = svc.parse_awards(read("legacy_awards.html"))
        self.assertEqual(len(awards), 4)
        self.assertFalse(awards[0]["detail"].startswith("Award"))
        self.assertFalse(any("19/136-138" in a["detail"] for a in awards))

    def test_news(self):
        items = svc.parse_news_index(read("legacy_news_index.html"))
        first = next(i for i in items if i["id"] == 44)
        self.assertEqual(first["date"], "2025-05-08")
        self.assertTrue(first["excerpt"])
        self.assertIn("โรงเรียนธรรมิกวิทยา", svc.parse_news_body(read("legacy_news44.html")))


@override_settings(LEGACY_IMPORT_HOSTS=["www.herblinebloom.com"])
class DownloaderTests(SimpleTestCase):
    def test_disallowed_host_is_skipped_without_request(self):
        report = svc.Report()
        dl = svc.Downloader(report, delay=0)
        self.assertIsNone(dl.file("https://www.kerraherb.com/a.jpg", "x"))
        self.assertEqual(report.skipped_hosts, {"www.kerraherb.com": 1})

    def test_localize_removes_disallowed_images(self):
        dl = svc.Downloader(svc.Report(), delay=0)
        html = '<p>ข้อความ<img src="https://www.kerraherb.com/a.jpg"></p>'
        self.assertEqual(svc.localize_html(html, dl, "x"), "<p>ข้อความ</p>")
