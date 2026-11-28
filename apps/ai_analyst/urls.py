from django.urls import path

from . import views

app_name = "ai"

urlpatterns = [
    path("", views.index, name="index"),
    path("c/<int:conversation_id>/", views.index, name="conversation"),
    path("ask/", views.ask, name="ask"),
    path("q/<int:pk>/", views.question_status, name="question"),
]
