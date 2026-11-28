from django.db import models


class DashboardPermission(models.Model):  # noqa: DJ008 - ไม่มีแถวข้อมูล ไม่ต้องมี __str__
    """ไม่มีตาราง ใช้แค่เป็นที่ผูกสิทธิ์พิเศษของหลังบ้าน"""

    class Meta:
        managed = False
        default_permissions = ()
        permissions = [
            ("view_reports", "ดูรายงานยอดขาย"),
            ("export_data", "ส่งออกข้อมูล Excel"),
            ("use_ai", "ใช้งานถาม AI"),
            ("manage_staff", "จัดการพนักงานและสิทธิ์"),
        ]
