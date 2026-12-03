#!/bin/sh
# ขอใบรับรอง HTTPS จาก Let's Encrypt ครั้งแรก (ครั้งต่อไป certbot ต่ออายุเอง)
# ต้องชี้ DNS ของ SITE_HOST และ REDIRECT_HOST มาที่เซิร์ฟเวอร์นี้ และเปิดพอร์ต 80/443 ก่อน
#
#   deploy/init-letsencrypt.sh             ขอใบรับรองจริง
#   STAGING=1 deploy/init-letsencrypt.sh   ลองกับเซิร์ฟเวอร์ทดสอบของ Let's Encrypt ก่อน (ไม่ติดโควตา)
#   SELF_SIGNED=1 deploy/init-letsencrypt.sh  ใบรับรองปลอมอย่างเดียว (ใช้ใน CI / ลองในเครื่อง)
#
# รันซ้ำได้ ใบที่ใช้อยู่ไม่ถูกลบ: ถ้าขอใบใหม่ไม่ผ่านจะใช้ใบเดิมต่อ
# การขอใบรับรองถือว่ายอมรับข้อตกลงของ Let's Encrypt: https://letsencrypt.org/repository/
set -eu
. deploy/lib.sh

[ "$DEPLOY_MODE" != "shared" ] || { echo "โหมด shared: ขอใบรับรองที่ proxy หน้าบ้านแทน (ดู docs/DEPLOY.md)" >&2; exit 2; }
check_ports_free

SITE_HOST="$(env_value SITE_HOST)"
REDIRECT_HOST="$(env_value REDIRECT_HOST)"
EMAIL="$(env_value LETSENCRYPT_EMAIL)"
[ -n "$SITE_HOST" ] && [ -n "$REDIRECT_HOST" ] || { echo "ตั้ง SITE_HOST และ REDIRECT_HOST ใน .env ก่อน" >&2; exit 2; }

LIVE="/etc/letsencrypt/live/$SITE_HOST"
RENEWAL="/etc/letsencrypt/renewal/$SITE_HOST.conf"

echo "1) ตรวจใบรับรอง ถ้ายังไม่มีสร้างใบชั่วคราวให้ Nginx เปิดได้"
$COMPOSE run --rm --no-deps -T --entrypoint sh certbot -c "
    set -e
    if [ -e '$LIVE/fullchain.pem' ]; then echo 'มีใบอยู่แล้ว ใช้ใบเดิม'; exit 0; fi
    mkdir -p '$LIVE'
    openssl req -x509 -nodes -newkey rsa:2048 -days 2 \
        -keyout '$LIVE/privkey.pem' -out '$LIVE/fullchain.pem' -subj '/CN=$SITE_HOST' 2>/dev/null" < /dev/null

if [ "${SELF_SIGNED:-}" = "1" ]; then
    echo "SELF_SIGNED=1: ใช้ใบรับรองชั่วคราว (เบราว์เซอร์จะเตือน) ไม่ขอจาก Let's Encrypt"
    exit 0
fi

[ -n "$EMAIL" ] || { echo "ตั้ง LETSENCRYPT_EMAIL ใน .env (ไว้รับแจ้งใบรับรองใกล้หมดอายุ)" >&2; exit 2; }

echo "2) เปิด Nginx"
$COMPOSE up -d --wait nginx

echo "3) ขอใบรับรองจริง"
STAGING_ARG=""
[ "${STAGING:-}" = "1" ] && STAGING_ARG="--staging"
# ใบชั่วคราว (ไม่มีไฟล์ renewal) ย้ายหลบให้ certbot สร้างใบจริง ถ้าไม่ผ่านย้ายกลับ
$COMPOSE run --rm --no-deps -T --entrypoint sh certbot -c "
    dummy=
    if [ ! -e '$RENEWAL' ]; then
        dummy='$LIVE.dummy'; rm -rf \"\$dummy\"; mv '$LIVE' \"\$dummy\"
    fi
    if certbot certonly --webroot -w /var/www/certbot $STAGING_ARG --cert-name '$SITE_HOST' \
        -d '$SITE_HOST' -d '$REDIRECT_HOST' --email '$EMAIL' --agree-tos --no-eff-email \
        --keep-until-expiring --non-interactive; then
        if [ -n \"\$dummy\" ]; then rm -rf \"\$dummy\"; fi
    else
        if [ -n \"\$dummy\" ]; then rm -rf '$LIVE'; mv \"\$dummy\" '$LIVE'; fi
        echo 'ขอใบรับรองไม่ผ่าน ใช้ใบเดิมต่อ ตรวจ DNS และพอร์ต 80 แล้วรันใหม่' >&2
        exit 1
    fi" < /dev/null

echo "4) โหลด Nginx ใหม่"
$COMPOSE exec -T nginx nginx -s reload < /dev/null
echo "เสร็จ: https://$SITE_HOST"
