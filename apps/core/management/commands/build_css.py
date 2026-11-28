"""
คอมไพล์ธีม Herbline (SCSS + Bootstrap ในเครื่อง) เป็นไฟล์ CSS ไฟล์เดียว

    python manage.py build_css            # แบบย่อ (production)
    python manage.py build_css --expanded # อ่านง่าย พร้อม source map (dev)

ใช้ libsass (Python) จึงไม่ต้องลง Node.js
"""
import sass
from django.conf import settings
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Compile static/scss/herbline.scss -> static/css/herbline.css"

    def add_arguments(self, parser):
        parser.add_argument("--expanded", action="store_true", help="ไม่ย่อไฟล์ (สำหรับ debug)")

    def handle(self, *args, **options):
        source = settings.SCSS_SOURCE
        output = settings.SCSS_OUTPUT
        output.parent.mkdir(parents=True, exist_ok=True)

        css = sass.compile(
            filename=str(source),
            output_style="expanded" if options["expanded"] else "compressed",
            include_paths=[str(source.parent), str(settings.BASE_DIR / "static" / "vendor")],
            precision=6,
        )
        output.write_text(css, encoding="utf-8")
        size_kb = output.stat().st_size / 1024
        self.stdout.write(self.style.SUCCESS(f"Built {output.relative_to(settings.BASE_DIR)} ({size_kb:.1f} KB)"))
