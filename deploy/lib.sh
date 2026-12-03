# ค่าที่สคริปต์ใน deploy/ ใช้ร่วมกัน (เรียกด้วย . deploy/lib.sh จากโฟลเดอร์โปรเจกต์)

env_value() {
    grep -E "^$1=" .env | tail -n 1 | cut -d= -f2- | tr -d '\r'
}

[ -f .env ] || { echo "ไม่พบ .env ให้รันจากโฟลเดอร์โปรเจกต์ และสร้าง .env จาก .env.example ก่อน" >&2; exit 2; }

COMPOSE="docker compose -f docker-compose.prod.yml"
SERVICES=""
DEPLOY_MODE="$(env_value DEPLOY_MODE)"

if [ "$DEPLOY_MODE" = "shared" ]; then
    # เครื่องที่ proxy ของระบบอื่นถือพอร์ต 80/443: ไม่เปิดพอร์ต ไม่ใช้ certbot ของเรา
    COMPOSE="$COMPOSE -f deploy/shared/docker-compose.shared.yml"
    SERVICES="db redis web worker beat nginx backup"
fi

# กันรันทับระบบอื่นบนเครื่องเดียวกัน
check_ports_free() {
    [ "$DEPLOY_MODE" = "shared" ] && return 0
    ours="$($COMPOSE ps -q nginx 2>/dev/null || true)"
    for port in 80 443; do
        for id in $(docker ps -q --no-trunc --filter "publish=$port"); do
            if [ "$id" != "$ours" ]; then
                echo "พอร์ต $port ถูกใช้โดย $(docker inspect -f '{{.Name}}' "$id") หยุดไว้ก่อน ไม่แตะระบบนั้น" >&2
                echo "ถ้าจะอยู่ร่วมเครื่องกัน ตั้ง DEPLOY_MODE=shared ใน .env (ดู docs/DEPLOY.md)" >&2
                exit 1
            fi
        done
    done
}
