"""
จัดการเนื้อหา: ใช้ view ชุดเดียวกับทุกประเภท (ข่าว หน้าเว็บ เคสรีวิว งานวิจัย รางวัล)
ตั้งค่าแต่ละประเภทไว้ใน KINDS
"""
from dataclasses import dataclass
from typing import Callable

from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.content.models import Article, Award, Page, ResearchDoc, ReviewCase, ReviewTag
from apps.content.services import content_admin_service
from apps.core.decorators import staff_required

from ..forms import ArticleForm, AwardForm, PageForm, ResearchDocForm, ReviewCaseForm
from ..selectors import list_selector
from .helpers import paginate


@dataclass(frozen=True)
class Kind:
    model: type
    form: type
    title: str
    queryset: Callable
    columns: tuple[tuple[str, str], ...]  # (ฟิลด์, หัวตาราง)
    can_delete: bool = True


KINDS: dict[str, Kind] = {
    "articles": Kind(Article, ArticleForm, "ข่าวสาร", lambda r: list_selector.articles(r.GET.get("q", "")),
                     (("title", "หัวข้อ"), ("published_at", "วันที่"), ("is_published", "เผยแพร่"))),
    "pages": Kind(Page, PageForm, "หน้าเว็บ", lambda r: list_selector.pages(),
                  (("title", "หัวข้อ"), ("slug", "ลิงก์"), ("is_published", "เผยแพร่")), can_delete=False),
    "reviews": Kind(ReviewCase, ReviewCaseForm, "เคสรีวิว", lambda r: list_selector.review_cases(r.GET.get("tag", "")),
                    (("image", "รูป"), ("tag", "กลุ่ม"), ("is_published", "เผยแพร่"))),
    "research": Kind(ResearchDoc, ResearchDocForm, "งานวิจัย", lambda r: list_selector.research_docs(),
                     (("title", "ชื่องานวิจัย"), ("file", "ไฟล์"), ("is_published", "เผยแพร่"))),
    "awards": Kind(Award, AwardForm, "รางวัล", lambda r: Award.objects.all(),
                   (("title", "ชื่อรางวัล"), ("awarded_on", "วันที่"), ("is_published", "เผยแพร่"))),
}


def _kind(kind: str) -> Kind:
    if kind not in KINDS:
        raise Http404
    return KINDS[kind]


def _check(request, k: Kind, action: str) -> None:
    if not request.user.has_perm(f"content.{action}_{k.model._meta.model_name}"):
        raise Http404


@staff_required()
def content_list(request, kind: str):
    k = _kind(kind)
    _check(request, k, "view")
    return render(request, "dashboard/content/list.html", {
        "kind": kind, "k": k, "kinds": KINDS,
        "page_obj": paginate(request, k.queryset(request), 40),
        "tags": ReviewTag.objects.only("name", "slug") if kind == "reviews" else None,
    })


@staff_required()
def content_edit(request, kind: str, pk: int | None = None):
    k = _kind(kind)
    _check(request, k, "change" if pk else "add")
    instance = get_object_or_404(k.model, pk=pk) if pk else k.model()
    form = k.form(request.POST or None, request.FILES or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        obj = content_admin_service.save(instance, dict(form.cleaned_data), user=request.user)
        messages.success(request, "บันทึกแล้ว")
        return redirect("dashboard:content_edit", kind=kind, pk=obj.pk)
    return render(request, "dashboard/content/edit.html", {"kind": kind, "k": k, "kinds": KINDS, "form": form, "obj": instance})


@require_POST
@staff_required()
def content_delete(request, kind: str, pk: int):
    k = _kind(kind)
    _check(request, k, "delete")
    if not k.can_delete:
        raise Http404
    content_admin_service.delete(get_object_or_404(k.model, pk=pk), user=request.user)
    messages.success(request, "ลบแล้ว")
    return redirect("dashboard:content", kind=kind)
