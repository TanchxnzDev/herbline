#!/bin/sh
# ย้อนกลับไปเวอร์ชันก่อนหน้า โดยใช้ image ที่ build ไว้แล้ว (ไม่ build ใหม่)
#   deploy/rollback.sh            ย้อนไปเวอร์ชันก่อนล่าสุดใน deploy/versions.log
#   deploy/rollback.sh 872c4ed    ย้อนไปเวอร์ชันที่ระบุ
#
# ข้อควรระวัง: ถ้าเวอร์ชันใหม่มี migration ที่เปลี่ยนโครงตาราง โค้ดเก่าอาจใช้กับฐานข้อมูลใหม่ไม่ได้
# ให้กู้ฐานข้อมูลจากไฟล์สำรองที่ deploy.sh ทำไว้ก่อน migrate ด้วย (ดู docs/DEPLOY.md)
set -eu

COMPOSE="docker compose -f docker-compose.prod.yml"

if [ -n "${1:-}" ]; then
    VERSION="$1"
else
    VERSION="$(awk '{print $2}' deploy/versions.log 2>/dev/null | tail -n 2 | head -n 1)"
fi
[ -n "$VERSION" ] || { echo "ไม่รู้ว่าจะย้อนไปเวอร์ชันไหน ระบุเอง: deploy/rollback.sh <เวอร์ชัน>" >&2; exit 2; }

if ! docker image inspect "herbline:$VERSION" > /dev/null 2>&1; then
    echo "ไม่มี image herbline:$VERSION ในเครื่อง ให้ checkout เวอร์ชันนั้นแล้วรัน deploy/deploy.sh แทน" >&2
    echo "image ที่มี:" >&2
    docker image ls herbline --format '  {{.Tag}}  {{.CreatedSince}}' >&2
    exit 1
fi

echo "== rollback ไป $VERSION =="
docker tag "herbline:$VERSION" herbline:current
$COMPOSE up -d --no-build --wait web worker beat
echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) $VERSION rollback" >> deploy/versions.log
$COMPOSE ps
