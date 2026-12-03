from celery import shared_task


@shared_task
def clear_sessions_task() -> None:
    """ลบ session ที่หมดอายุ ไม่ให้ตารางโตไปเรื่อย ๆ"""
    from django.core.management import call_command

    call_command("clearsessions")
