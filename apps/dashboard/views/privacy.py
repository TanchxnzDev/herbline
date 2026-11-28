from django.contrib import messages
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from apps.core.decorators import staff_required
from apps.privacy import selectors as privacy_selector
from apps.privacy.models import DataRequest
from apps.privacy.services import privacy_service

from .helpers import paginate


@staff_required("privacy.view_datarequest")
def request_list(request):
    status = request.GET.get("status", DataRequest.Status.NEW)
    return render(request, "dashboard/privacy/list.html", {
        "page_obj": paginate(request, privacy_selector.list_requests(status=status)),
        "status": status, "statuses": DataRequest.Status.choices,
    })


def _get(pk: int) -> DataRequest:
    req = privacy_selector.get_request(pk)
    if req is None:
        raise Http404
    return req


@staff_required("privacy.view_datarequest")
def request_detail(request, pk: int):
    return render(request, "dashboard/privacy/detail.html", {"req": _get(pk)})


@staff_required("privacy.view_datarequest")
def request_export(request, pk: int):
    """สำเนาข้อมูลของผู้ขอ ส่งให้ลูกค้าทางอีเมล/LINE ตามคำขอ"""
    req = _get(pk)
    if req.user is None:
        raise Http404
    resp = JsonResponse(privacy_service.export_user_data(req.user), json_dumps_params={"ensure_ascii": False, "indent": 2})
    resp["Content-Disposition"] = f'attachment; filename="data-{req.member_code or req.user_id}.json"'
    return resp


@require_POST
@staff_required("privacy.change_datarequest")
def request_anonymize(request, pk: int):
    req = _get(pk)
    if req.kind != DataRequest.Kind.DELETE or req.user is None or req.status != DataRequest.Status.NEW:
        messages.error(request, "ปิดบังข้อมูลได้เฉพาะคำขอลบข้อมูลที่ยังรอดำเนินการ")
        return redirect("dashboard:privacy_detail", pk=pk)
    try:
        privacy_service.anonymize_user(req.user_id, by=request.user)
    except privacy_service.PrivacyError as exc:
        messages.error(request, str(exc))
        return redirect("dashboard:privacy_detail", pk=pk)
    privacy_service.close_request(pk, status=DataRequest.Status.DONE,
                                  note=request.POST.get("note", "").strip() or "ปิดบังข้อมูลแล้ว", by=request.user)
    messages.success(request, "ปิดบังข้อมูลและปิดบัญชีแล้ว")
    return redirect("dashboard:privacy_detail", pk=pk)


@require_POST
@staff_required("privacy.change_datarequest")
def request_close(request, pk: int):
    status = request.POST.get("status")
    if status not in (DataRequest.Status.DONE, DataRequest.Status.REJECTED):
        messages.error(request, "สถานะไม่ถูกต้อง")
    else:
        privacy_service.close_request(pk, status=status, note=request.POST.get("note", "").strip(), by=request.user)
        messages.success(request, "บันทึกแล้ว")
    return redirect("dashboard:privacy_detail", pk=pk)
