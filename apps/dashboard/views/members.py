from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from apps.core.decorators import staff_required
from apps.core.services import audit_service
from apps.members.models import Member
from apps.members.selectors import member_selector
from apps.members.services import member_admin_service

from ..selectors import list_selector
from .helpers import paginate


@staff_required("members.view_member")
def member_list(request):
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    context = {"page_obj": paginate(request, list_selector.members(q=q, status=status)), "q": q, "status": status,
               "statuses": Member.Status.choices}
    template = "dashboard/members/_table.html" if request.htmx else "dashboard/members/list.html"
    return render(request, template, context)


@staff_required("members.view_member")
def member_detail(request, pk: int):
    member = list_selector.member_detail(pk)
    if member is None:
        raise Http404
    return render(request, "dashboard/members/detail.html", {
        "member": member,
        "stats": member_selector.dashboard_stats(member),
        "referrals": member_selector.list_direct_referrals(member)[:50],
        "orders": member_selector.list_recent_orders(member, limit=20),
        "history": audit_service.history_for(member),
    })


@require_POST
@staff_required("members.change_member")
def member_status(request, pk: int):
    status = request.POST.get("status", "")
    try:
        member_admin_service.set_status(pk, status, user=request.user)
        messages.success(request, "เปลี่ยนสถานะสมาชิกแล้ว")
    except (ValueError, Member.DoesNotExist):
        messages.error(request, "เปลี่ยนสถานะไม่สำเร็จ")
    return redirect("dashboard:member_detail", pk=pk)
