#!/bin/sh
# สำรองฐานข้อมูล + รูป/ไฟล์ที่อัปโหลด รันในคอนเทนเนอร์ backup (postgres:17-alpine)
#   sh /scripts/backup.sh once   สำรองทันที 1 ครั้ง (deploy.sh เรียกก่อน migrate)
#   sh /scripts/backup.sh loop   ทุกวันตามเวลา BACKUP_HOUR_UTC (ค่าเริ่ม 19 UTC = ตี 2 เวลาไทย)
#
# ไฟล์ที่ได้ใน /backups (โฟลเดอร์ backups/ บนเครื่อง):
#   db-YYYYmmdd-HHMMSS.dump        pg_dump แบบ custom (กู้คืนด้วย deploy/restore.sh)
#   media-YYYYmmdd-HHMMSS.tar.gz   รูปและไฟล์ที่อัปโหลด
# เก็บไว้ BACKUP_KEEP_DAYS วัน (ค่าเริ่ม 14) ไฟล์เก่ากว่านั้นลบอัตโนมัติ
set -eu
# ไฟล์สำรองมีข้อมูลลูกค้า: อ่านได้เฉพาะ root
umask 077

KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"
HOUR_UTC="${BACKUP_HOUR_UTC:-19}"
DIR=/backups

run_backup() {
    ts=$(date -u +%Y%m%d-%H%M%S)
    tmp="$DIR/.tmp-$ts"
    # ล้มกลางทาง: ลบไฟล์ครึ่ง ๆ กลาง ๆ ไม่ให้ถูกนับเป็นไฟล์สำรองที่ใช้ได้
    trap 'rm -f "$tmp".*' EXIT

    pg_dump --format=custom --file="$tmp.dump"
    # อ่านไฟล์กลับได้ = ไฟล์ไม่เสีย
    pg_restore --list "$tmp.dump" > /dev/null
    mv "$tmp.dump" "$DIR/db-$ts.dump"

    tar -C /media -czf "$tmp.tgz" .
    mv "$tmp.tgz" "$DIR/media-$ts.tar.gz"
    trap - EXIT

    # -mtime +N = เก่ากว่า N+1 วันเต็ม จึงใช้ KEEP_DAYS-1 ให้เหลือ KEEP_DAYS วันพอดี
    find "$DIR" -maxdepth 1 \( -name 'db-*.dump' -o -name 'media-*.tar.gz' \) -mtime +"$((KEEP_DAYS - 1))" -delete

    echo "backup ok: db-$ts.dump ($(du -h "$DIR/db-$ts.dump" | cut -f1)), media-$ts.tar.gz ($(du -h "$DIR/media-$ts.tar.gz" | cut -f1))"
}

mkdir -p "$DIR"
chmod 700 "$DIR"

case "${1:-once}" in
    once)
        run_backup
        ;;
    loop)
        # เพิ่งติดตั้ง/รีสตาร์ตแล้วยังไม่มีไฟล์ของวันนี้: สำรองเลย ไม่ต้องรอถึงตี 2
        if ! find "$DIR" -maxdepth 1 -name 'db-*.dump' -mmin -1440 | grep -q .; then
            run_backup || echo "backup FAILED" >&2
        fi
        while :; do
            now=$(date -u +%s)
            wait=$(( (HOUR_UTC * 3600 - now % 86400 + 86400) % 86400 ))
            [ "$wait" -eq 0 ] && wait=86400
            sleep "$wait"
            run_backup || echo "backup FAILED" >&2
        done
        ;;
    *)
        echo "usage: backup.sh once|loop" >&2
        exit 2
        ;;
esac
