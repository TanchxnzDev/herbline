from django.db.models import Q, QuerySet

from apps.billing.models import TaxDocument

LIST_FIELDS = ("id", "doc_type", "number", "issued_at", "title", "total", "vat_amount", "cancelled_at",
               "order__id", "order__number", "buyer")


def list_documents(*, q: str = "", doc_type: str = "") -> QuerySet[TaxDocument]:
    qs = TaxDocument.objects.select_related("order").only(*LIST_FIELDS)
    if doc_type:
        qs = qs.filter(doc_type=doc_type)
    if q:
        qs = qs.filter(Q(number__icontains=q) | Q(order__number__icontains=q))
    return qs


def get_document(**lookup) -> TaxDocument | None:
    return TaxDocument.objects.select_related("order", "reference").filter(**lookup).first()


def documents_for_order(order_id: int) -> list[TaxDocument]:
    return list(TaxDocument.objects.filter(order_id=order_id).order_by("id"))
