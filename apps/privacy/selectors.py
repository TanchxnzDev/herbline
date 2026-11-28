from apps.privacy.models import ConsentRecord, DataRequest


def requests_for_user(user, limit: int = 10) -> list[DataRequest]:
    return list(DataRequest.objects.filter(user=user).order_by("-created_at")[:limit])


def latest_consent(user) -> ConsentRecord | None:
    return ConsentRecord.objects.filter(user=user).order_by("-accepted_at").first()


def list_requests(*, status: str = ""):
    qs = DataRequest.objects.select_related("handled_by").only(
        "id", "member_code", "kind", "status", "due_at", "created_at", "handled_at", "user_id", "handled_by__username",
    )
    return qs.filter(status=status) if status else qs


def open_request_count() -> int:
    return DataRequest.objects.filter(status=DataRequest.Status.NEW).count()


def get_request(pk: int) -> DataRequest | None:
    return DataRequest.objects.select_related("user__member", "handled_by").filter(pk=pk).first()
