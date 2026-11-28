from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from . import views

app_name = "members"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("login/", views.MemberLoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(next_page="core:home"), name="logout"),
    path("register/", views.register, name="register"),
    path("orders/", views.orders, name="orders"),
    path("team/", views.team, name="team"),
    path("profile/", views.profile, name="profile"),
    path("privacy/", views.privacy, name="privacy"),
    path("privacy/export/", views.privacy_export, name="privacy_export"),
    path("line/login/", views.line_login, name="line_login"),
    path("line/callback/", views.line_callback, name="line_callback"),
    path("password-reset/", views.PasswordResetView.as_view(), name="password_reset"),
    path("password-reset/sent/", auth_views.PasswordResetDoneView.as_view(
        template_name="members/password_reset_done.html"), name="password_reset_done"),
    path("password-reset/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(
        template_name="members/password_reset_confirm.html",
        success_url=reverse_lazy("members:login")), name="password_reset_confirm"),
]
