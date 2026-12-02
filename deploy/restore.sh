#!/bin/sh
# กู้คืนฐานข้อมูล (และรูป/ไฟล์ ถ้าระบุ) จากไฟล์สำรอง **เขียนทับข้อมูลปัจจุบันทั้งหมด**
#   deploy/restore.sh backups/db-20261201-190000.dump [backups/media-20261201-190000.tar.gz]
# รันจากโฟลเดอร์โปรเจกต์บนเซิร์ฟเวอร์ ระหว่างกู้ เว็บจะปิดชั่วคราว (ประมาณ 1-2 นาที)
set -eu

COMPOSE="docker compose -f docker-compose.prod.yml"
DUMP="${1:-}"
MEDIA="${2:-}"

if [ -z "$DUMP" ] || [ ! -f "$DUMP" ]; then
    echo "usage: deploy/restore.sh <db-*.dump> [media-*.tar.gz]" >&2
    exit 2
fi
if [ -n "$MEDIA" ] && [ ! -f "$MEDIA" ]; then
    echo "ไม่พบไฟล์ $MEDIA" >&2
    exit 2
fi

if [ "${RESTORE_YES:-}" != "1" ]; then
    echo "จะเขียนทับฐานข้อมูลปัจจุบันด้วย $DUMP${MEDIA:+ และรูป/ไฟล์ด้วย $MEDIA}"
    echo "ข้อมูลที่เกิดหลังเวลาของไฟล์สำรองจะหายทั้งหมด พิมพ์ yes เพื่อยืนยัน:"
    read -r answer
    [ "$answer" = "yes" ] || { echo "ยกเลิก"; exit 1; }
fi

echo "1/4 ปิดเว็บและงานเบื้องหลัง"
$COMPOSE stop nginx web worker beat

echo "2/4 สร้างฐานข้อมูลใหม่และนำข้อมูลเข้า"
$COMPOSE exec -T db sh -c 'dropdb -U "$POSTGRES_USER" --if-exists --force "$POSTGRES_DB" && createdb -U "$POSTGRES_USER" "$POSTGRES_DB"'
# --no-owner/--no-acl: กู้บนเครื่องใหม่ที่ไม่มี role เดิมได้ (สิทธิ์ของ user AI ให้ใหม่ด้านล่าง)
$COMPOSE exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --no-acl --exit-on-error' < "$DUMP"
$COMPOSE exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -q' <<'SQL'
DO $$
BEGIN
    -- user อ่านอย่างเดียวของหน้าถาม AI (ถ้าสร้างไว้ตาม docs/DEV.md)
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'herbline_ai') THEN
        GRANT USAGE ON SCHEMA public TO herbline_ai;
        GRANT SELECT ON rpt_orders, rpt_order_items, rpt_products, rpt_members TO herbline_ai;
    END IF;
END $$;
SQL

if [ -n "$MEDIA" ]; then
    echo "3/4 กู้รูปและไฟล์ที่อัปโหลด"
    $COMPOSE run --rm --no-deps -T --user root --entrypoint sh web \
        -c 'find /app/media -mindepth 1 -delete && tar -C /app/media -xzf - && chown -R app /app/media' < "$MEDIA"
else
    echo "3/4 ข้ามรูป/ไฟล์ (ไม่ได้ระบุไฟล์ media)"
fi

echo "4/4 เปิดเว็บ"
$COMPOSE up -d --wait web worker beat nginx
echo "กู้คืนเสร็จ"
