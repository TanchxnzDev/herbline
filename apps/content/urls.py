from django.urls import path

from . import views

app_name = "content"

urlpatterns = [
    path("news/", views.article_list, name="articles"),
    path("news/<slug:slug>/", views.article_detail, name="article"),
    path("reviews/", views.review_list, name="reviews"),
    path("research/", views.research_list, name="research"),
    path("awards/", views.award_list, name="awards"),
    path("contact/", views.contact, name="contact"),
    # หน้าคงที่อื่น ๆ เช่น /about/ /factory/ (ต้องอยู่ท้ายสุด)
    path("<slug:slug>/", views.page_detail, name="page"),
]
