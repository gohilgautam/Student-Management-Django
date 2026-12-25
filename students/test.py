from base64 import b64encode
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import CommandError, call_command
from django.db import OperationalError
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from .models import Course, Student


class HealthCheckTests(TestCase):
    def test_public_health_check_queries_database(self):
        self.assertEqual(reverse("health_check"), "/api/health/")
        with self.assertNumQueries(1):
            response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "healthy", "database": "connected"})
        self.assertIn("no-store", response["Cache-Control"])

    @patch("students.views.connection.cursor", side_effect=OperationalError("private details"))
    def test_database_failure_returns_503_and_logs_error(self, cursor):
        with self.assertLogs("students.views", level="ERROR") as logs:
            response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "unhealthy", "database": "disconnected"})
        self.assertIn("Database health check failed", logs.output[0])
        self.assertNotIn("private details", logs.output[0])

    def test_post_is_rejected(self):
        self.assertEqual(self.client.post("/api/health/").status_code, 405)


class GreetTests(SimpleTestCase):
    def test_greet_runs_with_django_checks_enabled(self):
        output = StringIO()
        call_command("greet", "5", skip_checks=False, stdout=output, no_color=True)
        self.assertEqual(output.getvalue().strip(), "Creating 5 students")

    def test_greet_rejects_nonpositive_counts(self):
        for count in ("0", "-1"):
            with self.subTest(count=count), self.assertRaises(CommandError):
                call_command("greet", count)

class CommandOutputTests(SimpleTestCase):
    def test_addition(self):
        output = StringIO()
        call_command("addition", stdout=output)
        self.assertEqual(output.getvalue().strip(), "Total : 53")

    def test_student_status(self):
        for active, expected in [(False, "inactive"), (True, "Active")]:
            with self.subTest(active=active):
                output = StringIO()
                call_command("student_status", "Asha", active=active, stdout=output)
                self.assertEqual(output.getvalue().strip(), f"Asha is {expected}")

class ImportStudentTests(TestCase):
    def test_repeated_import_skips_existing_demo_students(self):
        output = StringIO()
        for _ in range(2):
            call_command("import_student", "2", stdout=output, no_color=True)

        self.assertEqual(Student.objects.count(), 2)
        self.assertEqual(output.getvalue().splitlines(), [
            "Created: 2 | Skipped: 0",
            "Created: 0 | Skipped: 2",
        ])

    def test_invalid_count_imports_nothing(self):
        for count in ("0", "1001"):
            with self.subTest(count=count), self.assertRaises(CommandError):
                call_command("import_student", count)
        self.assertFalse(Student.objects.exists())

class GuestAccessTests(APITestCase):
    def test_welcome_and_course_catalog_are_public(self):
        course = Course.objects.create(name="Python")
        self.assertEqual(self.client.get(reverse("permissions:public")).status_code, 200)
        response = self.client.get(reverse("permissions:public-course-list"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [{"id": course.pk, "name": "Python"}])

    def test_profile_and_roster_require_login(self):
        for route in ("permissions:profile", "school:student-list"):
            with self.subTest(route=route):
                self.assertEqual(self.client.get(reverse(route)).status_code, 403)

    def test_guest_cannot_create_courses(self):
        response = self.client.post(reverse("permissions:public-course-list"), {"name": "Python"})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Course.objects.exists())

@override_settings(
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
    CACHES={"default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "student-api-tests",
    }},
)
class StudentAPITests(APITestCase):
    password = "test-only-password"

    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects

        def create_user(role):
            user = users.create_user(username=role.lower(), password=cls.password)
            user.groups.add(Group.objects.get(name=role))
            return user

        cls.student = create_user("Student")
        cls.teacher = create_user("Teacher")
        cls.principal = create_user("Principal")
        cls.admin = users.create_user(username="admin", password=cls.password, is_staff=True)
        cls.assigned = Student.objects.create(
            user=cls.student, assigned_teacher=cls.teacher, name="Asha",
            email="asha@example.test", age=19, course="Python", marks=70,
        )
        cls.other = Student.objects.create(
            name="Ravi", email="ravi@example.test", age=20, course="Django", marks=65,
        )
        cls.assigned_url = reverse("school:student-detail", args=[cls.assigned.pk])
        cls.other_url = reverse("school:student-detail", args=[cls.other.pk])

    def use_basic_auth(self, user):
        credentials = b64encode(f"{user.username}:{self.password}".encode()).decode()
        self.client.credentials(HTTP_AUTHORIZATION=f"Basic {credentials}")

    def assert_roster(self, *students):
        response = self.client.get(reverse("school:student-list"))
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["count"], len(students))
        self.assertCountEqual([row["id"] for row in data["students"]], [s.pk for s in students])

    def assert_denied(self, response):
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["detail"], "You do not have permission for this action.")

    def assert_student_access(self):
        response = self.client.get(reverse("school:student-me"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["username"], self.student.username)
        self.assertEqual(response.json()["student"]["id"], self.assigned.pk)
        self.assert_denied(self.client.get(reverse("school:student-list")))

    def test_student_can_read_only_their_own_profile(self):
        self.use_basic_auth(self.student)
        self.assert_student_access()
        self.assertEqual(self.client.get(self.other_url).status_code, 404)

    def test_teacher_can_only_see_assigned_students(self):
        self.use_basic_auth(self.teacher)
        self.assert_roster(self.assigned)
        self.assertEqual(self.client.get(self.other_url).status_code, 404)

    def test_teacher_can_update_assigned_marks(self):
        self.use_basic_auth(self.teacher)
        response = self.client.patch(self.assigned_url, {"marks": 82}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["marks"], 82)
        self.assigned.refresh_from_db()
        self.assertEqual(self.assigned.marks, 82)

    def test_teacher_cannot_update_unassigned_marks(self):
        self.use_basic_auth(self.teacher)
        response = self.client.patch(self.other_url, {"marks": 82}, format="json")
        self.assertEqual(response.status_code, 404)
        self.other.refresh_from_db()
        self.assertEqual(self.other.marks, 65)

    def test_teacher_cannot_edit_personal_fields_or_set_invalid_marks(self):
        self.use_basic_auth(self.teacher)
        for data in ({"name": "Changed", "marks": 82}, {"marks": -1}, {"marks": 101}):
            with self.subTest(data=data):
                response = self.client.patch(self.assigned_url, data, format="json")
                self.assertEqual(response.status_code, 400)
                self.assigned.refresh_from_db()
                self.assertEqual((self.assigned.name, self.assigned.marks), ("Asha", 70))

    def test_teacher_cannot_delete_students(self):
        self.use_basic_auth(self.teacher)
        self.assert_denied(self.client.delete(self.assigned_url))
        self.assertTrue(Student.objects.filter(pk=self.assigned.pk).exists())

    def test_principal_has_read_only_access_to_full_roster(self):
        self.use_basic_auth(self.principal)
        self.assert_roster(self.assigned, self.other)
        response = self.client.patch(self.assigned_url, {"marks": 82}, format="json")
        self.assert_denied(response)
        self.assigned.refresh_from_db()
        self.assertEqual(self.assigned.marks, 70)

    def test_admin_can_view_full_roster_and_dashboard(self):
        self.use_basic_auth(self.admin)
        self.assert_roster(self.assigned, self.other)
        self.assertEqual(self.client.get(reverse("permissions:admin")).status_code, 200)

    def get_token_pair(self, route, data):
        response = self.client.post(reverse(route), data, format="json")
        self.assertEqual(response.status_code, 200)
        tokens = response.json()
        self.assertIsInstance(tokens["access"], str)
        self.assertIsInstance(tokens["refresh"], str)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
        return tokens

    def jwt_login(self, user):
        self.client.credentials()
        return self.get_token_pair("jwt:login", {"username": user.username, "password": self.password})

    def jwt_logout(self, refresh):
        response = self.client.post(reverse("jwt:logout"), {"refresh": refresh}, format="json")
        self.assertEqual(response.status_code, 204)

    def test_student_jwt_verification_rotation_and_logout(self):
        tokens = self.jwt_login(self.student)
        response = self.client.post(reverse("jwt:verify"), {"token": tokens["access"]}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assert_student_access()

        previous = {"refresh": tokens["refresh"]}
        rotated = self.get_token_pair("jwt:refresh", previous)
        self.assertNotEqual(rotated["refresh"], tokens["refresh"])
        refresh_url = reverse("jwt:refresh")
        self.assertEqual(self.client.post(refresh_url, previous, format="json").status_code, 401)

        self.jwt_logout(rotated["refresh"])
        response = self.client.post(refresh_url, {"refresh": rotated["refresh"]}, format="json")
        self.assertEqual(response.status_code, 401)

    def test_staff_roster_visibility_with_jwt(self):
        for user, visible in (
            (self.teacher, [self.assigned]),
            (self.admin, [self.assigned, self.other]),
            (self.principal, [self.assigned, self.other]),
        ):
            with self.subTest(username=user.username):
                tokens = self.jwt_login(user)
                self.assert_roster(*visible)
                self.jwt_logout(tokens["refresh"])
