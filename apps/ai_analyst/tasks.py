from celery import shared_task


@shared_task(time_limit=600, soft_time_limit=570, acks_late=True)
def run_ai_question_task(question_id: int) -> None:
    """ประมวลผลคำถาม AI (เรียก Claude + ดึงข้อมูลหลายรอบ ใช้เวลาหลายวินาทีถึงนาที)"""
    from .services.analyst_service import run

    run(question_id)
