from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.http import HttpResponse
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from apps.core.decorators import staff_required
from apps.core.templatetags.ui import baht, icon

User = get_user_model()


class StaffRequiredTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()

        @staff_required("auth.view_user")
        def view(request):
            return HttpResponse("ok")

        self.view = view

    def _call(self, user):
        request = self.factory.get("/staff/x/")
        request.user = user
        return self.view(request)

    def test_anonymous_redirects_to_login(self):
        from django.contrib.auth.models import AnonymousUser

        response = self._call(AnonymousUser())
        self.assertEqual(response.status_code, 302)

    def test_non_staff_gets_403(self):
        from django.core.exceptions import PermissionDenied

        user = User.objects.create_user("member", password="x")
        with self.assertRaises(PermissionDenied):
            self._call(user)

    def test_staff_without_perm_gets_403(self):
        from django.core.exceptions import PermissionDenied

        user = User.objects.create_user("staff", password="x", is_staff=True)
        with self.assertRaises(PermissionDenied):
            self._call(user)

    def test_staff_with_perm_ok(self):
        user = User.objects.create_user("staff2", password="x", is_staff=True)
        user.user_permissions.add(Permission.objects.get(codename="view_user"))
        user = User.objects.get(pk=user.pk)  # ล้าง permission cache
        self.assertEqual(self._call(user).status_code, 200)


class PagesTests(TestCase):
    def test_home(self):
        self.assertEqual(self.client.get(reverse("core:home")).status_code, 200)

    def test_dashboard_requires_staff(self):
        response = self.client.get(reverse("core:dashboard"))
        self.assertRedirects(response, f"{reverse('core:login')}?next={reverse('core:dashboard')}")

    def test_dashboard_for_staff(self):
        User.objects.create_user("boss", password="x", is_staff=True)
        self.client.login(username="boss", password="x")
        self.assertEqual(self.client.get(reverse("core:dashboard")).status_code, 200)

    @override_settings(DEBUG=False)
    def test_styleguide_hidden_in_production(self):
        self.assertEqual(self.client.get(reverse("core:styleguide")).status_code, 404)


class UiTagTests(TestCase):
    def test_baht(self):
        self.assertEqual(baht(1590), "฿1,590")
        self.assertEqual(baht("590.5", 2), "฿590.50")
        self.assertEqual(baht("abc"), "abc")

    def test_icon(self):
        self.assertIn("<svg", icon("cart"))
        self.assertIn('aria-hidden="true"', icon("cart"))
        self.assertIn('aria-label="ตะกร้า"', icon("cart", label="ตะกร้า"))
        self.assertEqual(icon("nope"), "")
