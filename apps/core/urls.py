from django.contrib.auth import views as auth_views
from django.urls import path, re_path

from apps.dashboard.views import overview

from . import legacy_redirects, views
from .forms import ThrottledAuthenticationForm

app_name = "core"

urlpatterns = [
    path("", views.home, name="home"),
    path("styleguide/", views.styleguide, name="styleguide"),
    path(
        "staff/login/",
        auth_views.LoginView.as_view(
            template_name="core/login.html", authentication_form=ThrottledAuthenticationForm,
            redirect_authenticated_user=True, next_page="core:dashboard",
        ),
        name="login",
    ),
    path("staff/logout/", auth_views.LogoutView.as_view(next_page="core:login"), name="logout"),
    path("staff/", overview.overview, name="dashboard"),
    # URL จากเว็บเดิม -> หน้าใหม่ (301)
    re_path(r"^(?P<name>[^/]+)\.html$", legacy_redirects.legacy_html, name="legacy_html"),
    re_path(r"^pro=(?P<rest>.+)$", legacy_redirects.legacy_query_path, name="legacy_query"),
]
