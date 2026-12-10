import json
import logging

from django.http import Http404, HttpResponse, HttpResponseBadRequest, HttpResponseForbidden
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from apps.notifications.services import group_service, line_api

logger = logging.getLogger(__name__)


@csrf_exempt
@require_POST
def line_webhook(request):
    """
    รับเหตุการณ์จาก LINE (ตั้ง URL นี้ใน LINE Developers > Messaging API > Webhook URL)
    ตอบ 200 เร็ว ๆ งานที่ต้องเรียก LINE กลับ (ตอบข้อความ, ดึงชื่อกลุ่ม) ส่งต่อให้ Celery
    """
    if not line_api.is_configured():
        raise Http404
    if not line_api.verify_signature(request.body, request.headers.get("X-Line-Signature", "")):
        return HttpResponseForbidden("bad signature")
    try:
        payload = json.loads(request.body)
    except ValueError:
        return HttpResponseBadRequest()
    for event in payload.get("events", []):
        source = event.get("source") or {}
        group_id = source.get("groupId", "")
        if source.get("type") != "group" or not group_id:
            continue  # สนใจเฉพาะกลุ่ม (แชท 1:1 / ห้องหลายคน ไม่ใช้)
        if event.get("type") == "join":
            group_service.on_join(group_id, event.get("replyToken", ""))
        elif event.get("type") == "leave":
            group_service.on_leave(group_id)
        elif event.get("type") == "message":
            # บอทอยู่ในกลุ่มมาก่อนตั้ง webhook (LINE ส่ง join ครั้งเดียว): พอมีคนพิมพ์ในกลุ่ม ก็บันทึกเป็นรออนุมัติ
            group_service.register_if_unknown(group_id)
    return HttpResponse("ok")
