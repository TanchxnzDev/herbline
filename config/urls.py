from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path

from apps.members import views as member_views

urlpatterns = [
    path("", include("apps.core.urls")),
    path("staff/ai/", include("apps.ai_analyst.urls")),
    path("staff/", include("apps.dashboard.urls")),
    path("products/", include("apps.catalog.urls")),
    path("", include("apps.orders.urls")),
    path("", include("apps.billing.urls")),
    path("account/", include("apps.members.urls")),
    path("", include("apps.notifications.urls")),
    path("r/<str:code>/", member_views.referral_link, name="referral_link"),
    # content มี catch-all "<slug>/" สำหรับหน้าคงที่ จึงต้องอยู่ท้ายสุด
    path("", include("apps.content.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
