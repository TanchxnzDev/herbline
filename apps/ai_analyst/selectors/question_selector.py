from apps.ai_analyst.models import AIConversation, AIQuestion


def recent_conversations(user, limit: int = 30):
    return AIConversation.objects.filter(user=user).only("id", "title", "updated_at")[:limit]


def get_conversation(user, pk: int) -> AIConversation | None:
    return AIConversation.objects.filter(user=user, pk=pk).first()


def conversation_questions(conversation: AIConversation):
    return AIQuestion.objects.filter(conversation=conversation).order_by("created_at")


def get_question(user, pk: int) -> AIQuestion | None:
    return AIQuestion.objects.filter(user=user, pk=pk).first()
