# คู่มือขึ้นเซิร์ฟเวอร์และดูแลระบบ (Production)

อ้างอิงชุดไฟล์ [docker-compose.prod.yml](../docker-compose.prod.yml) และสคริปต์ใน `deploy/`

## 1. สิ่งที่ต้องเตรียมก่อนติดตั้ง

* เซิร์ฟเวอร์ Linux ที่มี **Docker** และ **Docker Compose v2** (`docker compose`)
* ชี้ DNS (`A` record) ทั้งโดเมนหลัก (`SITE_HOST` เช่น `www.herblinebloom.com`) และโดเมนรอง (`REDIRECT_HOST` เช่น `herblinebloom.com`) มาที่ IP ของเซิร์ฟเวอร์
* เปิด Firewall เฉพาะพอร์ต `22` (SSH), `80` (HTTP สำหรับ Let's Encrypt), `443` (HTTPS) — ส่วน PostgreSQL และ Redis อยู่ในเครือข่ายภายในของ Docker เท่านั้น

---

## 2. ติดตั้งครั้งแรก

### 2.1 ดาวน์โหลดโค้ดและตั้งค่า `.env`

```sh
git clone <REPO_URL> herbline
cd herbline
cp .env.example .env
```

แก้ค่าใน `.env` ให้ครบ (ห้าม commit `.env` ขึ้น git):

* **ความปลอดภัยและโดเมน:** `SECRET_KEY` (สุ่มข้อความยาวๆ ใหม่), `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `SITE_URL`, `SITE_HOST`, `REDIRECT_HOST`, `LETSENCRYPT_EMAIL`
* **ฐานข้อมูล:** `POSTGRES_PASSWORD` และ `DATABASE_URL` (ให้รหัสผ่านตรงกัน)
* **การชำระเงิน:** `PAYMENT_GATEWAY=omise`, `OMISE_PUBLIC_KEY`, `OMISE_SECRET_KEY` (production ห้ามตั้ง `PAYMENT_GATEWAY=mock` ระบบจะไม่ยอมสตาร์ต)
* **อีเมลและแจ้งเตือน:** `EMAIL_URL`, `DEFAULT_FROM_EMAIL`, `ADMINS` (รับแจ้ง error 500 และงาน Celery ที่ล้ม), `STOCK_ALERT_EMAILS`
* **เว็บทดสอบ:** ตั้ง `SITE_IS_TEST=True` (ห้าม Google เก็บ, มีแถบแจ้ง, ปิด HSTS) ตอนเปิดจริงเปลี่ยนเป็น `False`
* **ค่าส่ง:** `FREE_SHIPPING_MIN` (ยอดสินค้าถึงเท่านี้ส่งฟรี), `SHIPPING_FEE` (ต่ำกว่านั้น), เก็บเงินปลายทาง `COD_ENABLED` / `COD_SHIPPING_FEE` (คงที่ต่อคำสั่งซื้อ ไม่ได้ส่งฟรี)
* **พนักงาน:** `STAFF_2FA_REQUIRED=True` ทุกคนต้องตั้งแอป Authenticator ตอนล็อกอินครั้งแรก ทำโทรศัพท์หายให้ผู้ดูแลกด "ล้างการตั้งค่า" ที่หน้าพนักงาน
* **คำสั่งซื้อที่ไม่จ่าย:** `UNPAID_ORDER_HOURS` (ค่าเริ่ม 48 ชั่วโมง) ยกเลิกและคืนสต็อกเอง 0 = ปิด
* **อื่นๆ (ถ้าใช้):** `LINE_CHANNEL_ID`, `LINE_CHANNEL_SECRET`, `ANTHROPIC_API_KEY`

### 2.2 ขอใบรับรอง HTTPS (Let's Encrypt)

ถ้าอยากทดสอบกับเซิร์ฟเวอร์ทดสอบของ Let's Encrypt ก่อนเพื่อไม่ให้ติดโควตา:

```sh
STAGING=1 sh deploy/init-letsencrypt.sh
```

เมื่อมั่นใจแล้ว ขอใบรับรองจริง:

```sh
sh deploy/init-letsencrypt.sh
```

รันซ้ำได้ ถ้าขอใบใหม่ไม่ผ่าน ระบบใช้ใบเดิมต่อ

(หลังจากนี้ container `certbot` จะต่ออายุให้อัตโนมัติทุก 12 ชั่วโมง และ `nginx` จะ reload ทุก 6 ชั่วโมง)

### 2.3 เปิดระบบครั้งแรก

```sh
sh deploy/deploy.sh
```

สคริปต์ `deploy.sh` จะทำงาน 5 ขั้นตอนตามลำดับ:
1. Build Docker image เป็น `herbline:<git_commit>` และติด tag `herbline:current`
2. เปิด `db` และ `redis`
3. สำรองข้อมูลก่อน migrate
4. รัน `python manage.py migrate --noinput`
5. เปิดทุก service (`web`, `worker`, `beat`, `nginx`, `certbot`, `backup`) และรอ healthcheck

### 2.4 ข้อมูลเริ่มต้นหลังติดตั้ง

สร้างบัญชีผู้ดูแลระบบ และนำเข้าข้อมูลที่อยู่ไทย (ถ้ายังไม่มี):

```sh
docker compose -f docker-compose.prod.yml exec web python manage.py createsuperuser
docker compose -f docker-compose.prod.yml exec web python manage.py import_thai_address data/thai_address
```

> **ถ้าเปิดใช้ฟีเจอร์ถาม AI (`/staff/ai/`):** สร้าง PostgreSQL user `herbline_ai` ที่อ่านได้เฉพาะ view `rpt_*` ตามคำสั่ง SQL ใน [docs/DEV.md](DEV.md) แล้วตั้ง `DATABASE_READONLY_URL` ใน `.env`

ตรวจความพร้อมหลังเปิด:

```sh
docker compose -f docker-compose.prod.yml ps
curl -fsS https://www.herblinebloom.com/healthz
```

ผลลัพธ์ของ `/healthz` ต้องได้ `{"status": "ok", ...}`

---

## 3. อัปเดตเวอร์ชันใหม่

```sh
git pull
sh deploy/deploy.sh
```

`deploy.sh` จะสำรองฐานข้อมูลและ `media` เก็บไว้ให้ก่อนรัน `migrate` ทุกครั้ง และจด commit hash ลงใน `deploy/versions.log`

---

## 4. ย้อนเวอร์ชัน (Rollback)

### กรณีโค้ดใหม่ไม่มี migration ที่เปลี่ยนโครงตาราง

```sh
# ย้อนกลับไปเวอร์ชันก่อนล่าสุดใน deploy/versions.log
sh deploy/rollback.sh

# หรือระบุ commit hash เอง
sh deploy/rollback.sh <commit_hash>
```

### กรณีโค้ดใหม่มี migration ที่เปลี่ยนโครงตาราง

โค้ดเวอร์ชันเก่าอาจทำงานกับตารางใหม่ไม่ได้ ให้กู้ฐานข้อมูลกลับไปไฟล์สำรองที่ `deploy.sh` สร้างไว้ก่อน migrate ด้วย:

```sh
sh deploy/rollback.sh <commit_hash>
sh deploy/restore.sh backups/db-<ก่อน_migrate>.dump
```

---

## 5. สำรองและกู้คืนข้อมูล

### การสำรองอัตโนมัติ

Service `backup` จะสำรองข้อมูลทุกวันเวลา `BACKUP_HOUR_UTC` (ค่าเริ่มต้น `19` = ตี 2 เวลาไทย) เก็บไว้ในโฟลเดอร์ `backups/` นาน `BACKUP_KEEP_DAYS` วัน (ค่าเริ่มต้น 14 วัน) โดยได้ไฟล์คู่กัน:

* `backups/db-YYYYmmdd-HHMMSS.dump` (ฐานข้อมูล PostgreSQL แบบ custom format)
* `backups/media-YYYYmmdd-HHMMSS.tar.gz` (รูปสินค้าและไฟล์ที่อัปโหลดทั้งหมด)

หากต้องการสั่งสำรองทันทีด้วยมือ:

```sh
docker compose -f docker-compose.prod.yml run --rm --no-deps backup sh /scripts/backup.sh once
```

### การกู้คืนข้อมูล (Restore)

> **คำเตือน:** การกู้คืนจะเขียนทับข้อมูลปัจจุบันทั้งหมด และปิดเว็บชั่วคราวประมาณ 1–2 นาที

```sh
# กู้ทั้งฐานข้อมูลและรูป/ไฟล์ที่อัปโหลด
sh deploy/restore.sh backups/db-YYYYmmdd-HHMMSS.dump backups/media-YYYYmmdd-HHMMSS.tar.gz

# หรือกู้เฉพาะฐานข้อมูล
sh deploy/restore.sh backups/db-YYYYmmdd-HHMMSS.dump
```

สคริปต์จะปิด `nginx`, `web`, `worker`, `beat` ชั่วคราว, ล้างและนำเข้าฐานข้อมูลใหม่ (พร้อมคืนสิทธิ์ให้ `herbline_ai` ถ้ามี), คืน `/app/media` แล้วเปิดระบบกลับมา

---

## 6. เก็บสำเนาไฟล์สำรองนอกเซิร์ฟเวอร์ (สำคัญ)

โฟลเดอร์ `backups/` อยู่บนดิสก์เครื่องเดียวกับเซิร์ฟเวอร์ หากเครื่องหรือดิสก์เสียหายไฟล์สำรองจะหายไปด้วย ควรซิงก์โฟลเดอร์ `backups/` ออกไปเก็บที่อื่นเป็นประจำทุกวัน (เช่น หลังเวลาตี 2 ในช่วงตี 3)

ตัวอย่างการใช้ `rclone` ไปยัง Object Storage (เช่น Cloudflare R2 / AWS S3) ผ่าน `cron` บนโฮสต์:

```cron
0 3 * * * rclone sync /path/to/herbline/backups remote:herbline-backups --quiet
```

หรือใช้ `rsync` ดึงจากเครื่องสำรองอีกเครื่องหนึ่ง:

```sh
rsync -az --delete user@server:/path/to/herbline/backups/ /local/herbline-backups/
```

---

## 7. การตรวจสอบและดู Log

* **ดูสถานะทุก container และ healthcheck:**
  ```sh
  docker compose -f docker-compose.prod.yml ps
  ```
  (service `backup` มี healthcheck ที่จะขึ้น `unhealthy` หากไม่มีไฟล์สำรองใหม่เกิน 26 ชั่วโมง)
* **ดู log แบบเรียลไทม์:**
  ```sh
  docker compose -f docker-compose.prod.yml logs -f web worker
  ```
  (Docker หมุนไฟล์ log อัตโนมัติที่ 10MB x 5 ไฟล์ต่อ service)
* **แจ้งเตือน Error 500:** เมื่อเกิด error 500 หรือ Celery task ล้มเหลว ระบบจะส่งอีเมลหา `ADMINS` โดยจำกัดความถี่ 1 ครั้งต่อ 10 นาทีสำหรับ error เดิม
* **เงินเข้าหลังยกเลิกคำสั่งซื้อ:** ระบบส่งอีเมลหา `ADMINS` ให้ตัดสินใจคืนเงินหรือสร้างคำสั่งซื้อใหม่
* ระบบไม่ยอมสตาร์ตถ้า `SECRET_KEY` หรือรหัสฐานข้อมูลยังเป็นค่าตัวอย่าง

---

## 8. ย้ายสินค้าและเนื้อหาจากเครื่อง dev (ฐานข้อมูลปลายทางต้องใหม่)

ตัวนำเข้า (`import_legacy_*`) ดึงจากโดเมนเว็บเดิม ต้องทำให้เสร็จก่อนย้าย DNS หรือใช้วิธีนี้แทน (ไม่เอาสมาชิกและคำสั่งซื้อ):

```sh
# เครื่อง dev
python manage.py dumpdata catalog.category catalog.product catalog.productimage content -o content.json
# เซิร์ฟเวอร์: ล้างหน้าที่ migration สร้าง (slug ซ้ำ) แล้วโหลด
$COMPOSE exec -T web python manage.py shell -c "from apps.content.models import Page; Page.objects.all().delete()"
$COMPOSE exec -T web python manage.py loaddata --format=json - < content.json
tar -C media --exclude=./payments -czf - . | ssh เซิร์ฟเวอร์ "cd /opt/herbline && $COMPOSE exec -T web tar -C /app/media -xzf -"
```

สต็อกในไฟล์ไม่มีประวัติ ให้ปิดตัดสต็อกในชุดที่ย้าย แล้วรับเข้าใหม่จากหลังบ้าน

---

## 9. อยู่ร่วมเครื่องกับระบบอื่น (`DEPLOY_MODE=shared`)

ใช้เมื่อพอร์ต 80/443 เป็นของ proxy ระบบอื่น Herbline จะไม่เปิดพอร์ตและไม่ใช้ certbot ของตัวเอง `deploy.sh`, `rollback.sh`, `restore.sh` ใช้ได้ตามปกติ (ถ้าไม่ตั้งค่านี้ `deploy.sh` จะหยุดเมื่อพบว่าพอร์ตไม่ว่าง)

1. ตั้ง `DEPLOY_MODE=shared` ใน `.env` แล้วรัน `sh deploy/deploy.sh`
2. ต่อ proxy หน้าบ้านเข้า network (priority ต่ำ ไม่ให้ย้ายทางออกและพอร์ตของ proxy):
   `docker network connect --gw-priority -1 herbline_edge <ชื่อ proxy>`
   ต้องทำใหม่ทุกครั้งที่ container ของ proxy ถูกสร้างใหม่ ไม่งั้น Herbline ขึ้น 502 (ระบบอื่นไม่กระทบ)
3. เพิ่ม server block ตาม `deploy/shared/front-proxy.conf.template`: วางส่วน HTTP ก่อน ขอใบรับรอง แล้วจึงวางส่วน HTTPS และ `nginx -t` ก่อน reload ทุกครั้ง

ห้ามลบใบรับรองขณะที่ server block ยังอยู่ proxy จะเปิดใหม่ไม่ได้และระบบอื่นดับไปด้วย
