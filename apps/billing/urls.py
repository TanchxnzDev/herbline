from django.urls import path

from . import views

app_name = "billing"

urlpatterns = [
    path("orders/<uuid:public_id>/documents/<str:number>/", views.document, name="document"),
    path("orders/<uuid:public_id>/documents/<str:number>/pdf/", views.document_pdf, name="document_pdf"),
]
