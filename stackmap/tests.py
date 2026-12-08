"""Site-wide hardening tests: custom error pages, CSRF failure page and security headers."""
from django.http import HttpResponse
from django.test import Client, TestCase, override_settings
from django.urls import include, path

from accounts.models import User


def broken_view(request):
    raise RuntimeError("Simulated failure")


def ok_view(request):
    return HttpResponse("ok")


# A URLconf with the real routes plus one view that always fails, used to test the 500 page.
urlpatterns = [
    path("boom/", broken_view),
    path("ok/", ok_view),
    path("", include("stackmap.urls")),
]


@override_settings(DEBUG=False)
class ErrorPageTests(TestCase):
    def assert_no_debug_page(self, response):
        content = response.content.decode()
        self.assertNotIn("Traceback", content)
        self.assertNotIn("Django tried these URL patterns", content)
        self.assertNotIn("DEBUG = True", content)

    def test_unknown_url_shows_custom_404(self):
        response = self.client.get("/this-page-does-not-exist/")
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, "Page not found", status_code=404)
        self.assert_no_debug_page(response)

    def test_unknown_ids_show_404_not_a_crash(self):
        user = User.objects.create_user("eva", "eva@example.com", "Str0ng-Passphrase!", role=User.Role.EVALUATOR)
        self.client.force_login(user)
        for url in ("/requests/999999/", "/microcredentials/999999/", "/requests/mappings/999999/edit/"):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 404, url)
            self.assert_no_debug_page(response)

    @override_settings(ROOT_URLCONF="stackmap.tests")
    def test_server_error_shows_custom_500(self):
        client = Client(raise_request_exception=False)
        with self.assertLogs("django.request", level="ERROR"):
            response = client.get("/boom/")
        self.assertEqual(response.status_code, 500)
        self.assertContains(response, "Something went wrong", status_code=500)
        self.assertNotIn("Simulated failure", response.content.decode())
        self.assert_no_debug_page(response)

    def test_csrf_failure_shows_friendly_page(self):
        client = Client(enforce_csrf_checks=True)
        response = client.post("/login/", {"username": "x", "password": "y"})
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "Your form has expired", status_code=403)


class SecurityHeaderTests(TestCase):
    @override_settings(ROOT_URLCONF="stackmap.tests")
    def test_security_headers(self):
        response = self.client.get("/ok/")
        self.assertEqual(response["X-Frame-Options"], "DENY")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response["Referrer-Policy"], "same-origin")

    def test_session_cookie_is_http_only(self):
        from django.conf import settings
        self.assertTrue(settings.SESSION_COOKIE_HTTPONLY)
        self.assertTrue(settings.CSRF_COOKIE_HTTPONLY)
