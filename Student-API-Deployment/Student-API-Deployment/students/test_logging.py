from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase

from .middleware import api_request_logging


class ApiLoggingTests(SimpleTestCase):
    def test_login_omits_sensitive_inputs(self):
        with self.assertLogs("students.api") as logs:
            response = self.client.post(
                "/api/v1/auth/login/?q=private-query",
                {"password": "private-password"},
                HTTP_AUTHORIZATION="Bearer private-token",
            )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(len(logs.output), 1)
        self.assertRegex(
            logs.output[0],
            r"^WARNING:students.api:method=POST view=student_auth:login status=400 duration_ms=\d+\.\d{2}$",
        )

    def test_response_levels_and_unresolved_paths(self):
        request = RequestFactory().get("/api/private-value/")
        for status, level in [(200, "INFO"), (404, "WARNING"), (503, "ERROR")]:
            response = HttpResponse(status=status)
            handler = api_request_logging(lambda request: response)
            with self.assertLogs("students.api") as logs:
                self.assertIs(handler(request), response)
            self.assertEqual(logs.records[0].levelname, level)
            self.assertIn("view=unresolved", logs.output[0])
            self.assertNotIn("private-value", logs.output[0])

    def test_health_probe_is_quiet(self):
        handler = api_request_logging(lambda request: HttpResponse())
        with self.assertNoLogs("students.api"):
            handler(RequestFactory().get("/healthz/"))
