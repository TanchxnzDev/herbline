#!/bin/sh
# ขอใบรับรอง HTTPS จาก Let's Encrypt ครั้งแรก (ครั้งต่อไป certbot ต่ออายุเอง)
# ต้องชี้ DNS ของ SITE_HOST และ REDIRECT_HOST มาที่เซิร์ฟเวอร์นี้ และเปิดพอร์ต 80/443 ก่อน
#
#   deploy/init-letsencrypt.sh             ขอใบรับรองจริง
#   STAGING=1 deploy/init-letsencrypt.sh   ลองกับเซิร์ฟเวอร์ทดสอบของ Let's Encrypt ก่อน (ไม่ติดโควตา)
#   SELF_SIGNED=1 deploy/init-letsencrypt.sh  ใบรับรองปลอมอย่างเดียว (ใช้ใน CI / ลองในเครื่อง)
#
# การขอใบรับรองถือว่ายอมรับข้อตกลงของ Let's Encrypt: https://letsencrypt.org/repository/
set -eu

COMPOSE="docker compose -f docker-compose.prod.yml"

env_value() {
    grep -E "^$1=" .env | tail -n 1 | cut -d= -f2-
}
SITE_HOST="$(env_value SITE_HOST)"
REDIRECT_HOST="$(env_value REDIRECT_HOST)"
EMAIL="$(env_value LETSENCRYPT_EMAIL)"
[ -n "$SITE_HOST" ] && [ -n "$REDIRECT_HOST" ] || { echo "ตั้ง SITE_HOST และ REDIRECT_HOST ใน .env ก่อน" >&2; exit 2; }

LIVE="/etc/letsencrypt/live/$SITE_HOST"

echo "1) สร้างใบรับรองชั่วคราว ให้ Nginx เปิดได้"
$COMPOSE run --rm --no-deps --entrypoint sh certbot -c "
    mkdir -p '$LIVE' &&
    openssl req -x509 -nodes -newkey rsa:2048 -days 2 \
        -keyout '$LIVE/privkey.pem' -out '$LIVE/fullchain.pem' -subj '/CN=$SITE_HOST' 2>/dev/null"

if [ "${SELF_SIGNED:-}" = "1" ]; then
    echo "SELF_SIGNED=1: ใช้ใบรับรองชั่วคราว (เบราว์เซอร์จะเตือน) ไม่ขอจาก Let's Encrypt"
    exit 0
fi

[ -n "$EMAIL" ] || { echo "ตั้ง LETSENCRYPT_EMAIL ใน .env (ไว้รับแจ้งใบรับรองใกล้หมดอายุ)" >&2; exit 2; }

echo "2) เปิด Nginx"
$COMPOSE up -d --wait nginx

echo "3) ลบใบรับรองชั่วคราว แล้วขอของจริง"
$COMPOSE run --rm --no-deps --entrypoint sh certbot -c "
    rm -rf '$LIVE' '/etc/letsencrypt/archive/$SITE_HOST' '/etc/letsencrypt/renewal/$SITE_HOST.conf'"
STAGING_ARG=""
[ "${STAGING:-}" = "1" ] && STAGING_ARG="--staging"
$COMPOSE run --rm --no-deps --entrypoint certbot certbot certonly --webroot -w /var/www/certbot \
    $STAGING_ARG -d "$SITE_HOST" -d "$REDIRECT_HOST" \
    --email "$EMAIL" --agree-tos --no-eff-email --rsa-key-size 4096 --non-interactive

echo "4) โหลด Nginx ใหม่"
$COMPOSE exec nginx nginx -s reload
echo "เสร็จ: https://$SITE_HOST"
