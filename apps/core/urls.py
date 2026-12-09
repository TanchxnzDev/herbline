from django.contrib.auth import views as auth_views
from django.contrib.sitemaps.views import sitemap
from django.urls import path, re_path
from django.views.decorators.cache import cache_page

from apps.dashboard.views import overview

from . import legacy_redirects, otp_views, views
from .forms import ThrottledAuthenticationForm
from .health import healthz
from .sitemaps import SITEMAPS

app_name = "core"

urlpatterns = [
    path("", views.home, name="home"),
    path("styleguide/", views.styleguide, name="styleguide"),
    path("robots.txt", views.robots_txt, name="robots"),
    path("healthz", healthz, name="healthz"),
    # cache 1 ชั่วโมง: สินค้า ~130 รายการ สร้างใหม่ทุกครั้งไม่จำเป็น
    path("sitemap.xml", cache_page(3600)(sitemap), {"sitemaps": SITEMAPS}, name="sitemap"),
    path(
        "staff/login/",
        auth_views.LoginView.as_view(
            template_name="core/login.html", authentication_form=ThrottledAuthenticationForm,
            redirect_authenticated_user=True, next_page="core:dashboard",
        ),
        name="login",
    ),
    path("staff/2fa/", otp_views.otp_verify, name="otp_verify"),
    path("staff/2fa/setup/", otp_views.otp_setup, name="otp_setup"),
    path("staff/logout/", auth_views.LogoutView.as_view(next_page="core:login"), name="logout"),
    path("staff/", overview.overview, name="dashboard"),
    # URL จากเว็บเดิม -> หน้าใหม่ (301)
    re_path(r"^(?P<name>[^/]+)\.html$", legacy_redirects.legacy_html, name="legacy_html"),
    re_path(r"^pro=(?P<rest>.+)$", legacy_redirects.legacy_query_path, name="legacy_query"),
    re_path(r"^news(?P<nid>\d+)\.ap$", legacy_redirects.legacy_news, name="legacy_news"),
]
