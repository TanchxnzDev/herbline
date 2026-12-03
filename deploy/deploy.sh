#!/bin/sh
# ขึ้นเวอร์ชันใหม่: build -> สำรองข้อมูล -> migrate -> เปิด service ใหม่ -> รอ /healthz ผ่าน
#   git pull && deploy/deploy.sh
# เวอร์ชัน = git commit ปัจจุบัน ถูกจดไว้ใน deploy/versions.log (ใช้กับ rollback.sh)
set -eu

COMPOSE="docker compose -f docker-compose.prod.yml"
APP_VERSION="$(git rev-parse --short HEAD)"
export APP_VERSION

echo "== deploy $APP_VERSION =="

echo "1/5 build image herbline:$APP_VERSION"
$COMPOSE build web
docker tag "herbline:$APP_VERSION" herbline:current
# ต่อจากนี้ทุกคำสั่งใช้ herbline:current
unset APP_VERSION
VERSION="$(git rev-parse --short HEAD)"

echo "2/5 เปิดฐานข้อมูล"
$COMPOSE up -d --wait db redis
# ให้ user app เป็นเจ้าของ volume media ก่อน (กันกรณี backup ที่รันเป็น root สร้าง volume เปล่าขึ้นมาก่อน)
$COMPOSE run --rm --no-deps --user root --entrypoint sh web -c 'chown -R app:app /app/media && chmod 755 /app/media'

echo "3/5 สำรองข้อมูลก่อน migrate (ถ้า migrate พัง กู้จากไฟล์นี้ได้)"
$COMPOSE run --rm --no-deps backup sh /scripts/backup.sh once

echo "4/5 migrate"
$COMPOSE run --rm --no-deps web python manage.py migrate --noinput

echo "5/5 เปิด service เวอร์ชันใหม่"
$COMPOSE up -d --wait --remove-orphans

echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) $VERSION" >> deploy/versions.log
$COMPOSE ps
echo "== deploy $VERSION เสร็จ =="
