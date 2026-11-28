from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST

from apps.core.decorators import staff_required

from .selectors import question_selector
from .services import analyst_service

EXAMPLES = [
    "ยอดขายเดือนนี้เทียบกับเดือนที่แล้วเป็นอย่างไร",
    "สินค้าขายดี 10 อันดับในรอบ 30 วัน",
    "หมวดไหนทำยอดได้มากที่สุดปีนี้",
    "เดือนนี้มีสมาชิกกี่คนที่ PV ถึง 400 แล้ว",
    "ลูกค้าจังหวัดไหนสั่งซื้อมากที่สุด",
    "สินค้าที่ยังไม่ได้ตั้ง PV มีอะไรบ้าง",
]


@staff_required("dashboard.use_ai")
def index(request, conversation_id: int | None = None):
    conversation = None
    if conversation_id:
        conversation = question_selector.get_conversation(request.user, conversation_id)
        if conversation is None:
            raise Http404
    return render(request, "ai_analyst/index.html", {
        "conversation": conversation,
        "questions": question_selector.conversation_questions(conversation) if conversation else [],
        "conversations": question_selector.recent_conversations(request.user),
        "examples": EXAMPLES,
        "usage": analyst_service.month_usage() if request.user.is_superuser or request.user.has_perm("dashboard.manage_staff") else None,
    })


@require_POST
@staff_required("dashboard.use_ai")
def ask(request):
    conversation = None
    if cid := request.POST.get("conversation"):
        conversation = question_selector.get_conversation(request.user, int(cid))
    try:
        q = analyst_service.ask(request.user, request.POST.get("question", ""), conversation)
    except analyst_service.AILimitError as exc:
        if request.htmx:
            return render(request, "ai_analyst/partials/error.html", {"error": str(exc)})
        messages.error(request, str(exc))
        return redirect("ai:index")
    if request.htmx and conversation:
        # ถามต่อในชุดเดิม: เพิ่มกล่องคำถามใหม่ต่อท้าย
        return render(request, "ai_analyst/partials/question.html", {"q": q})
    response = redirect("ai:conversation", conversation_id=q.conversation_id)
    if request.htmx:
        response["HX-Redirect"] = response["Location"]
    return response


@require_GET
@staff_required("dashboard.use_ai")
def question_status(request, pk: int):
    q = question_selector.get_question(request.user, pk)
    if q is None:
        raise Http404
    return render(request, "ai_analyst/partials/question.html", {"q": q})
