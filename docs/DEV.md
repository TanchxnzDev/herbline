# คู่มือนักพัฒนา (เครื่อง local)

## ติดตั้งครั้งแรก
```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements\local.txt
copy .env.example .env   # แล้วแก้ค่า (ดูหมายเหตุด้านล่าง)
.venv\Scripts\python manage.py build_css
.venv\Scripts\python manage.py migrate
.venv\Scripts\python manage.py runserver
```

### ยังไม่มี Docker / Postgres / Redis ในเครื่อง
ใน `.env` ตั้งค่า:
```
DATABASE_URL=sqlite:///db.sqlite3
CELERY_TASK_ALWAYS_EAGER=True
REDIS_URL=
```
งาน Celery จะรันทันทีใน process เดียวกัน (ใช้ตอน dev เท่านั้น)

### มี Docker แล้ว
```powershell
docker compose up -d db redis
```
แล้วตั้ง `DATABASE_URL=postgres://herbline:herbline@localhost:5432/herbline`, `REDIS_URL=redis://localhost:6379/0`, `CELERY_TASK_ALWAYS_EAGER=False`
และรัน worker แยก: `.venv\Scripts\celery -A config worker -l info --pool=solo` (Windows ต้องใช้ `--pool=solo`)

## คำสั่งที่ใช้บ่อย
| คำสั่ง | ทำอะไร |
|---|---|
| `python manage.py build_css` | คอมไพล์ `static/scss` -> `static/css/herbline.css` (แก้ SCSS แล้วต้องรันใหม่) |
| `python manage.py build_css --expanded` | แบบไม่ย่อ อ่านง่าย |
| `python manage.py test apps` | รัน test |
| `python manage.py import_legacy_catalog` | นำเข้าสินค้า + รูปจากเว็บเดิม (รันซ้ำได้ จะอัปเดตของเดิม) |
| `python manage.py import_legacy_pages` | นำเข้าข้อความหน้าเกี่ยวกับเรา/ทฤษฎี/โรงงาน/แผนรายได้ (ไม่เขียนทับหน้าที่มีแล้ว) |
| `python manage.py check --deploy --settings=config.settings.production` | ตรวจค่าความปลอดภัยก่อน deploy |

## หน้าที่มีตอนนี้
| URL | หน้า |
|---|---|
| `/` | หน้าแรก |
| `/products/` , `/products/c/<หมวด>/` , `/products/<slug>/` | ร้านค้า / หมวด / หน้าสินค้า (ค้นหา เรียง กรองด้วย HTMX) |
| `/about/` `/theory/` `/factory/` `/museum/` `/affiliate/` | หน้าเนื้อหาคงที่ (Page) |
| `/news/` `/reviews/` `/research/` `/awards/` `/contact/` | ข่าว / เคสรีวิว / งานวิจัย / รางวัล / ติดต่อ |
| `/about.html` , `/pro=...prodid=...` | URL เว็บเดิม -> redirect 301 ไปหน้าใหม่ |
| `/styleguide/` | รวมคอมโพเนนต์ UI (เฉพาะ DEBUG หรือพนักงาน) |
| `/staff/login/` | ล็อกอินหลังบ้าน |
| `/staff/` | ภาพรวมหลังบ้าน (ข้อมูลตัวอย่าง) |

## บัญชีทดสอบในเครื่อง (SQLite dev เท่านั้น ห้ามใช้บน production)
- ผู้ใช้ `demo` / รหัส `demo-pass-1234` (is_staff) เข้าที่ `/staff/login/`
- สมาชิก `100001` (ผู้แนะนำ) และ `100002` (สมัครผ่านลิงก์ของ 100001) / รหัส `Herb-test-pass-9` เข้าที่ `/account/login/`

## กฎหลัก
- Bootstrap/ฟอนต์/ไอคอน/JS ทั้งหมดอยู่ใน `static/` ห้ามใช้ CDN
- ไอคอนใช้ `{% load ui %}{% icon "ชื่อ" %}` (SVG inline ใน `apps/core/templatetags/ui.py`)
- ไม่มีอิโมจิ ไม่มี gradient
- Logic อยู่ใน `services/` (เขียน) และ `selectors/` (อ่าน) ของแต่ละ app, view แค่รับ request -> เรียก -> ตอบ
- งานช้า (อีเมล, AI, API ภายนอก, PDF) ต้องเป็น Celery task
- หน้าหลังบ้านต้องมี `@staff_required(...)` ทุกหน้า

## ย้ายเนื้อหาจากเว็บเดิม
| คำสั่ง | ทำอะไร |
|---|---|
| `python manage.py import_legacy_media` | เคสรีวิว งานวิจัย รางวัล ข่าว และรูปในหน้าเนื้อหา (รันซ้ำได้) |
| `python manage.py import_legacy_media --only news research` | เฉพาะบางส่วน: reviews research awards news pages |

ไฟล์จากโดเมนอื่นจะถูกข้าม จนกว่าจะเพิ่มโดเมนใน `.env` เช่น
`LEGACY_IMPORT_HOSTS=www.herblinebloom.com,herblinebloom.com,www.kerraherb.com,www.drpatrclinic.org`
แล้วรันคำสั่งซ้ำ (PDF ที่ยังไม่ได้โหลดจะเปิดผ่านลิงก์เดิมไปก่อน)

## สั่งซื้อและชำระเงิน (เฟส 2)
| URL | หน้า |
|---|---|
| `/cart/` | ตะกร้า (แก้จำนวน/ลบด้วย HTMX) |
| `/checkout/` | กรอกที่อยู่ + เลือกวิธีชำระเงิน |
| `/orders/<uuid>/` | หน้าคำสั่งซื้อ + QR PromptPay (เช็กสถานะทุก 3 วินาที) |
| `/payments/omise/webhook/` | ตั้งเป็น webhook URL ใน Omise Dashboard |

ค่าใน `.env`:
- `PAYMENT_GATEWAY=mock` ตอน dev: QR ทดสอบ + ปุ่ม "จำลองการชำระเงินสำเร็จ" (เฉพาะ DEBUG) / `omise` ของจริง (production ห้ามใช้ mock)
- `OMISE_PUBLIC_KEY`, `OMISE_SECRET_KEY` ใช้ test key (`pkey_test_` / `skey_test_`) ก่อนเปิดจริง
- `PAYMENT_CARD_ENABLED=False` ชำระด้วยบัตรต้องโหลด Omise.js จากโดเมน Omise (ข้อกำหนดความปลอดภัยบัตร) ยังปิดไว้
- `SHIPPING_FEE`, `FREE_SHIPPING_MIN` ค่าส่ง และยอดขั้นต่ำส่งฟรี (0 = ไม่ใช้)
- `SITE_URL` ใช้สร้างลิงก์ในอีเมลและ return URL ของธนาคาร

ข้อมูลจังหวัด/อำเภอ/ตำบล (77 / 930 / 7,436 จาก kongvut/thai-province-data, MIT) อยู่ใน `data/thai_address/` นำเข้าด้วย `python manage.py import_thai_address data/thai_address` (ถ้ายังไม่นำเข้า หน้า checkout จะให้พิมพ์ที่อยู่เอง)

## สมาชิก (เฟส 3)
| URL | หน้า |
|---|---|
| `/account/login/` `/account/register/` | เข้าสู่ระบบ (รหัสสมาชิก / เบอร์โทร / อีเมล) และสมัครสมาชิก |
| `/account/` | ภาพรวม: PV เดือนนี้เทียบเป้า, ทีม, ลิงก์แนะนำ, คำสั่งซื้อล่าสุด |
| `/account/team/` `/account/orders/` `/account/profile/` | ทีมของฉัน / คำสั่งซื้อ / ข้อมูลส่วนตัว + ผูก LINE |
| `/account/line/login/` | LINE Login (ต้องตั้ง `LINE_CHANNEL_ID`, `LINE_CHANNEL_SECRET` และ callback URL `<SITE_URL>/account/line/callback/` ใน LINE Developers) |
| `?ref=<รหัส>` หรือ `/r/<รหัส>/` | ลิงก์แนะนำ: จำรหัสใน session 30 วัน ใช้เป็นผู้แนะนำตอนสมัครและตอนลูกค้าทั่วไปสั่งซื้อ |

- รหัสสมาชิก = 100000 + ลำดับ, สายงานเก็บเป็น `path` เช่น `/1/5/23/` (หา downline ทุกชั้นได้ใน query เดียว)
- สมาชิกที่สถานะใช้งานได้ราคาสมาชิก (`Product.member_price`) ถ้าสินค้ากำหนดไว้
- คำสั่งซื้อของสมาชิก: `referrer_code` = ผู้แนะนำของสมาชิกคนนั้น / ลูกค้าทั่วไป = รหัสจากลิงก์
- `MEMBER_MONTHLY_PV_TARGET` (ค่าเริ่มต้น 400)

## หลังบ้าน (เฟส 4) `/staff/`
| เมนู | ทำอะไรได้ | สิทธิ์ที่ต้องมี |
|---|---|---|
| ภาพรวม | ยอดวันนี้/เดือนนี้ (เทียบเดือนก่อน), รอจัดส่ง, รอชำระ, สมาชิกใหม่, กราฟ 14 วัน, สินค้าใกล้หมด | พนักงานทุกคน |
| คำสั่งซื้อ | ค้นหา/กรองสถานะ/ช่วงวันที่, ใส่เลขพัสดุ (ส่งอีเมลแจ้งลูกค้า), เปลี่ยนสถานะตามลำดับที่อนุญาต, รับชำระนอกระบบ, ยกเลิก (คืนสต็อก), พิมพ์ใบปะหน้าหลายรายการ | orders.view/change_order |
| สินค้า | เพิ่ม/แก้ไข + รูปแกลเลอรี, โหมด "แก้ราคา / PV" แก้หลายรายการในตารางเดียว, เปิด/ปิดขาย/แนะนำ/ขายดี หลายรายการ | catalog.*_product |
| สมาชิก | ค้นหา, ดู PV/ทีม/คำสั่งซื้อ, ระงับ/เปิดใช้งาน | members.*_member |
| เนื้อหา | ข่าว, หน้าเว็บ, เคสรีวิว, งานวิจัย, รางวัล (พิมพ์ข้อความธรรมดาได้ ระบบแปลงเป็นย่อหน้าให้) | content.* |
| รายงาน | สรุปตามช่วงเวลา, กราฟรายวัน, สินค้าขายดี, ตามหมวด, ลูกค้า, ผู้แนะนำ | dashboard.view_reports |
| ส่งออก Excel | คำสั่งซื้อ, รายการสินค้าที่ขาย, สินค้า, สมาชิก | dashboard.export_data |
| พนักงานและสิทธิ์ | เพิ่มพนักงาน, กำหนดบทบาท | dashboard.manage_staff |

บทบาท (สร้างอัตโนมัติหลัง `migrate`, แก้ที่ `apps/dashboard/roles.py`): ผู้ดูแลระบบ / ฝ่ายขาย / คลังสินค้า / คอนเทนต์
ทุกการแก้ไขของพนักงานบันทึกใน `AuditLog` และแสดงเป็น "ประวัติการแก้ไข" ในหน้ารายละเอียด

## ถาม AI (เฟส 6) `/staff/ai/`
- พนักงานที่มีสิทธิ์ `dashboard.use_ai` (ผู้ดูแลระบบ, ฝ่ายขาย) ถามเป็นภาษาไทย ถามต่อในชุดเดิมได้ (จำ 4 ข้อก่อนหน้า)
- ทำงานใน Celery: `apps/ai_analyst/services/analyst_service.py` วนเรียก Claude (Anthropic Python SDK) + เครื่องมือ ไม่เกิน `AI_MAX_STEPS` รอบ หน้าเว็บ poll ทุก 2 วินาที
- เครื่องมือ (`services/tools.py`): สรุปยอดขาย, สินค้าขายดี, ยอดตามหมวด, ภาพรวมสมาชิก/PV, `run_sql`, `show_chart`, `show_table`
- `run_sql` อ่านได้เฉพาะ view `rpt_orders`, `rpt_order_items`, `rpt_products`, `rpt_members` (ไม่มีชื่อ/เบอร์/อีเมล/ที่อยู่) ผ่าน `services/sql_guard.py`:
  ตรวจข้อความ (SELECT เดียว, ห้ามคำสั่งแก้ไข, อ้างได้เฉพาะ rpt_*) + connection อ่านอย่างเดียว + SQLite authorizer / PostgreSQL READ ONLY + timeout 5 วินาที + สูงสุด 200 แถว
- Production (PostgreSQL) ต้องสร้าง user อ่านอย่างเดียวแล้วตั้ง `DATABASE_READONLY_URL`:
  ```sql
  CREATE ROLE herbline_ai LOGIN PASSWORD '...';
  GRANT CONNECT ON DATABASE herbline TO herbline_ai;
  GRANT USAGE ON SCHEMA public TO herbline_ai;
  GRANT SELECT ON rpt_orders, rpt_order_items, rpt_products, rpt_members TO herbline_ai;
  ```
- ค่าใน `.env`: `ANTHROPIC_API_KEY`, `AI_MODEL` (ค่าเริ่มต้น `claude-opus-5-5`), `AI_EFFORT` (`high`), `AI_MAX_STEPS` (8), `AI_HOURLY_LIMIT` (30 คำถาม/คน/ชม.)
- เปิด refusal fallback ฝั่ง server (`fallbacks="default"`) ไว้: ถ้ารุ่นหลักปฏิเสธคำถาม API จะให้รุ่นอื่นตอบแทนในคำขอเดียวกัน
- ค่าใช้จ่าย: เก็บ token และประมาณราคา (USD) ทุกคำถาม ผู้ดูแลเห็นยอดรวมเดือนนี้ในหน้าถาม AI (ราคาตั้งใน `AI_PRICING`)
- ตอน dev ที่ไม่มี Redis (`CELERY_TASK_ALWAYS_EAGER=True`) คำถามจะรันจนเสร็จในคำขอเดียว หน้าเว็บจะรอจนได้คำตอบ

## ใบเสร็จ / ใบกำกับภาษี (S4)
- ระบบออกใบเสร็จให้อัตโนมัติเมื่อคำสั่งซื้อชำระเงิน เลขที่ `RC<ปี>-000001` เรียงต่อเนื่องแยกตามปี (ใบกำกับเต็มรูป `TX`, ใบลดหนี้ `CN`)
- **ก่อนเปิดใช้จริง** ต้องกรอก "ข้อมูลบริษัท" ในหลังบ้าน (ชื่อนิติบุคคล, เลขผู้เสียภาษี, จด VAT หรือไม่) ให้ตรงกับที่จดทะเบียน
- ยกเลิกคำสั่งซื้อที่จ่ายแล้ว ระบบออกใบลดหนี้ให้เอง เอกสารห้ามลบ/แก้ (ถ้าต้องเปลี่ยนให้ออกใบใหม่)
- PDF ใช้ WeasyPrint ซึ่งต้องมี Pango: ใน Docker/Linux ทำงานเลย บน Windows ไม่มี PDF แต่เปิดหน้าเอกสารแล้วกดพิมพ์/บันทึกเป็น PDF จาก browser ได้
- คำสั่งซื้อที่ชำระก่อนมีระบบนี้ กดปุ่ม "ออกใบเสร็จ" ในหน้าคำสั่งซื้อหลังบ้าน

## PDPA (S5)
- หน้า `/privacy/` สร้างจาก migration เป็นร่างตั้งต้น แก้ได้ที่หลังบ้าน > เนื้อหา > หน้าเว็บ **ต้องให้เจ้าของกิจการยืนยันชื่อนิติบุคคลและผู้ติดต่อ และควรให้ผู้รู้กฎหมายตรวจก่อนเปิดใช้จริง**
- แก้เนื้อหานโยบายแล้วให้เปลี่ยน `PRIVACY_POLICY_VERSION` ใน `.env` ระบบเก็บว่าใครยอมรับฉบับไหน เมื่อไร (สมัครสมาชิก / เข้าสู่ระบบด้วย LINE)
- สมาชิกดาวน์โหลดข้อมูลตัวเองและส่งคำขอแก้/ลบ/คัดค้านได้ที่ `/account/privacy/` พนักงาน (ผู้ดูแลระบบ) จัดการที่หลังบ้าน > คำขอข้อมูลส่วนบุคคล ต้องตอบภายใน 30 วัน
- "ลบข้อมูล" = ปิดบังชื่อ/เบอร์/อีเมล/ที่อยู่ และปิดบัญชี แต่เก็บรหัสสมาชิกและสายงาน ยอดเงินในคำสั่งซื้อ และใบเสร็จ/ใบกำกับภาษี (กฎหมายภาษีให้เก็บ 5 ปี)
- ใช้เฉพาะคุกกี้ที่จำเป็น จึงเป็นแถบแจ้งให้ทราบ ไม่ใช่ขอความยินยอม ถ้าเพิ่มเครื่องมือวิเคราะห์/โฆษณาภายหลัง ต้องเปลี่ยนเป็นขอความยินยอมก่อนโหลด

## สต็อก (S6) `/staff/stock/`
- บันทึกเฉพาะสินค้าที่เปิด "ตัดสต็อก" ทุกการเปลี่ยนยอดเป็น 1 แถวใน `StockMovement` (ขาย, คืนจากยกเลิก, รับเข้า, ตัดออก, ปรับตามยอดตรวจนับ, ยอดตั้งต้น) พร้อมผู้ทำและคำสั่งซื้อ
- เปลี่ยนยอดได้ทาง `apps/catalog/services/stock_service.py` เท่านั้น ฟอร์มแก้สินค้าไม่มีช่องสต็อกแล้ว (ยกเว้นสินค้าใหม่ = ยอดตั้งต้น) ให้ใช้การ์ดสต็อกในหน้าแก้สินค้า หรือหน้ารับสินค้าเข้า
- ตารางแก้ราคา: ช่องสต็อกถือเป็นยอดตรวจนับ ใช้ได้เฉพาะคนที่มีสิทธิ์ปรับสต็อก (ผู้ดูแลระบบ, คลังสินค้า)
- ตั้ง "แจ้งเตือนเมื่อเหลือ" ได้รายสินค้า (ค่าเริ่ม 5) เมื่อยอดลดลงถึงเส้นจะส่งอีเมล 1 ครั้งไปที่ `STOCK_ALERT_EMAILS` ถ้าไม่ได้ตั้ง ส่งหาพนักงานบทบาทผู้ดูแลระบบ/คลังสินค้าที่มีอีเมล
- SQLite (dev): view `rpt_*` ของ AI ถูกลบก่อน migrate และสร้างใหม่หลัง migrate เพราะ SQLite แก้ตารางด้วยการสร้างใหม่ ซึ่งทำให้ view พัง (`apps/ai_analyst/reporting_views.py`) PostgreSQL ไม่ต้องทำ
