FROM python:3.13-slim

# WEB_CONCURRENCY = จำนวน worker ของ gunicorn (แนะนำ 2 x จำนวน CPU + 1) ปรับได้ใน .env
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DJANGO_SETTINGS_MODULE=config.settings.production \
    WEB_CONCURRENCY=3

WORKDIR /app

# Pango/HarfBuzz สำหรับ WeasyPrint (จัดสระ/วรรณยุกต์ไทยใน PDF ใบเสร็จ)
RUN apt-get update \
    && apt-get install -y --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements/ requirements/
RUN pip install --no-cache-dir -r requirements/production.txt

COPY . .

# คอมไพล์ธีมและรวม static ตอน build (ใช้ SECRET_KEY ชั่วคราว ไม่ใช่ของจริง)
RUN SECRET_KEY=build-only-not-used-at-runtime-0123456789 DATABASE_URL=sqlite:////tmp/build.db PAYMENT_GATEWAY=omise \
    python manage.py build_css && \
    SECRET_KEY=build-only-not-used-at-runtime-0123456789 DATABASE_URL=sqlite:////tmp/build.db PAYMENT_GATEWAY=omise \
    python manage.py collectstatic --noinput

# media ต้องเป็นของ user app ก่อน mount volume (volume ใหม่จะได้สิทธิ์ตามนี้)
RUN useradd --create-home app && mkdir -p /app/media && chown -R app /app
USER app

EXPOSE 8000
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--timeout", "60", "--access-logfile", "-"]
