"""หลังบ้าน: แจ้งเตือน LINE (อนุมัติกลุ่ม, เลือกเหตุการณ์, ส่งทดสอบ, ดูโควตาและประวัติ)"""
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.core.cache import cache
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.core.decorators import staff_required
from apps.notifications import events
from apps.notifications.models import LineGroup
from apps.notifications.selectors import notify_selector
from apps.notifications.services import group_service, line_api, notify_service
from apps.notifications.tasks import (
    QUOTA_CACHE_KEY,
    push_notification_task,
    refresh_group_info_task,
    refresh_quota_task,
)

VIEW_PERM = "notifications.view_linegroup"
CHANGE_PERM = "notifications.change_linegroup"


@staff_required(VIEW_PERM)
def line_index(request):
    quota = cache.get(QUOTA_CACHE_KEY)
    # โควตาเก่ากว่า 10 นาที: ขอค่าใหม่เบื้องหลัง (หน้านี้ไม่รอ LINE)
    if line_api.is_configured() and (not quota or quota["checked_at"] < timezone.now() - timedelta(minutes=10)):
        refresh_quota_task.delay()
    return render(request, "dashboard/line/index.html", {
        "groups": notify_selector.list_groups(),
        "notifications": notify_selector.recent_notifications(),
        "quota": quota,
        "event_choices": events.CHOICES,
        "default_events": events.DEFAULT_EVENTS,
        "configured": line_api.is_configured(),
        "enabled": settings.LINE_BOT_ENABLED,
        "webhook_url": f"{settings.SITE_URL.rstrip('/')}{reverse('notifications:line_webhook')}",
    })


def _group(pk: int) -> LineGroup:
    group = LineGroup.objects.filter(pk=pk).first()
    if group is None:
        raise Http404
    return group


@require_POST
@staff_required(CHANGE_PERM)
def group_save(request, pk: int):
    """อนุมัติ (ถ้ายังไม่อนุมัติ) หรือบันทึกการตั้งค่าเหตุการณ์/ข้อมูลลูกค้า"""
    group = _group(pk)
    selected = request.POST.getlist("events")
    show_full = request.POST.get("show_full") == "1"
    if group.status == LineGroup.Status.APPROVED:
        group_service.update_settings(group, by=request.user, selected_events=selected, show_full=show_full)
        messages.success(request, f"บันทึกการตั้งค่ากลุ่ม {group} แล้ว")
    elif group.status == LineGroup.Status.LEFT:
        messages.error(request, "บอทไม่ได้อยู่ในกลุ่มนี้แล้ว เชิญบอทเข้ากลุ่มใหม่ก่อน")
    else:
        group_service.approve(group, by=request.user, selected_events=selected, show_full=show_full)
        messages.success(request, f"อนุมัติกลุ่ม {group} แล้ว กดส่งข้อความทดสอบเพื่อตรวจได้")
    return redirect("dashboard:line")


@require_POST
@staff_required(CHANGE_PERM)
def group_reject(request, pk: int):
    group = _group(pk)
    group_service.reject(group, by=request.user)
    messages.success(request, f"หยุดส่งเข้ากลุ่ม {group} และให้บอทออกจากกลุ่มแล้ว")
    return redirect("dashboard:line")


@require_POST
@staff_required(CHANGE_PERM)
def group_test(request, pk: int):
    group = _group(pk)
    if group.status != LineGroup.Status.APPROVED:
        messages.error(request, "ส่งทดสอบได้เฉพาะกลุ่มที่อนุมัติแล้ว")
    elif not line_api.can_send():
        messages.error(request, "ยังส่งไม่ได้: ตั้ง LINE_BOT_ENABLED=True และใส่ token ใน .env ก่อน")
    else:
        n = notify_service.queue_test(group)
        push_notification_task.delay(n.pk)
        messages.success(request, f"ส่งข้อความทดสอบเข้ากลุ่ม {group} แล้ว ดูผลในประวัติด้านล่าง")
    return redirect("dashboard:line")


@require_POST
@staff_required(CHANGE_PERM)
def group_refresh(request, pk: int):
    refresh_group_info_task.delay(_group(pk).pk)
    messages.success(request, "กำลังดึงชื่อกลุ่มและจำนวนสมาชิกจาก LINE รีเฟรชหน้านี้อีกครั้งในอีกสักครู่")
    return redirect("dashboard:line")


@require_POST
@staff_required(CHANGE_PERM)
def notification_resend(request, pk: int):
    if notify_service.requeue(pk):
        messages.success(request, "ส่งอีกครั้งแล้ว")
    else:
        messages.error(request, "ส่งซ้ำได้เฉพาะรายการที่ส่งไม่สำเร็จ")
    return redirect("dashboard:line")


@require_POST
@staff_required(VIEW_PERM)
def quota_refresh(request):
    refresh_quota_task.delay()
    messages.success(request, "กำลังขอตัวเลขโควตาจาก LINE รีเฟรชหน้านี้อีกครั้งในอีกสักครู่")
    return redirect("dashboard:line")
