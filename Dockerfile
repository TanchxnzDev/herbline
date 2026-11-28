FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DJANGO_SETTINGS_MODULE=config.settings.production

WORKDIR /app

# Pango/HarfBuzz สำหรับ WeasyPrint (จัดสระ/วรรณยุกต์ไทยใน PDF ใบเสร็จ)
RUN apt-get update && apt-get install -y --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0     && rm -rf /var/lib/apt/lists/*

COPY requirements/ requirements/
RUN pip install --no-cache-dir -r requirements/production.txt

COPY . .

# คอมไพล์ธีมและรวม static ตอน build (ใช้ SECRET_KEY ชั่วคราว ไม่ใช่ของจริง)
RUN SECRET_KEY=build-only DATABASE_URL=sqlite:////tmp/build.db PAYMENT_GATEWAY=omise \
    python manage.py build_css && \
    SECRET_KEY=build-only DATABASE_URL=sqlite:////tmp/build.db PAYMENT_GATEWAY=omise \
    python manage.py collectstatic --noinput

RUN useradd --create-home app && chown -R app /app
USER app

EXPOSE 8000
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--timeout", "60"]
