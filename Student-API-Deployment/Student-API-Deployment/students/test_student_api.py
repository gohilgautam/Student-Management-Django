"""Run from the directory with manage.py using
python manage.py test students.test_student_api -v 2
"""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.urls import reverse
from rest_framework.test import APITestCase

from .models import Student


class StudentAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.manager = User.objects.create_user(username="manager")
        cls.viewer = User.objects.create_user(username="viewer")
        cls.learner = User.objects.create_user(username="learner")
        cls.unlinked = User.objects.create_user(username="unlinked")
        permissions = Permission.objects.filter(
            content_type__app_label="students", content_type__model="student"
        )
        cls.manager.user_permissions.add(*permissions)
        cls.viewer.user_permissions.add(permissions.get(codename="view_student"))
        cls.student = Student.objects.create(
            name="Gautam", email="gautam@example.com", age=22,
            course="Python", marks=85, user=cls.learner,
        )
        cls.other = Student.objects.create(
            name="Priya", email="priya@example.com", age=21, course="Django", marks=0
        )
        cls.collection = reverse("students_api")
        cls.detail = reverse("student_detail_api", kwargs={"pk": cls.student.pk})
        cls.profile = reverse("my_profile_api")
        cls.payload = {
            "name": "  Asha   Shah ", "email": "asha@example.com",
            "course": "Python", "age": 20, "marks": 35,
        }

    def setUp(self):
        self.client.force_authenticate(user=self.manager)

    def test_home_is_public_but_records_are_private(self):
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(reverse("home_api")).status_code, 200)
        for url in (self.collection, self.detail, self.profile):
            with self.subTest(url=url):
                self.assertIn(self.client.get(url).status_code, (401, 403))

    def test_list_omits_private_fields(self):
        response = self.client.get(self.collection)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 2)
        self.assertEqual(set(response.data["students"][0]), {
            "id", "name", "course", "age", "marks", "result"
        })

    def test_existing_name_and_course_filters(self):
        response = self.client.get(self.collection, {"name": "AUT", "course": "python"})
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["students"][0]["id"], self.student.pk)

    def test_zero_is_a_valid_marks_filter(self):
        response = self.client.get(self.collection, {"min_marks": 0, "max_marks": 0})
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["students"][0]["result"], "Fail")

    def test_invalid_filter_ranges(self):
        for params in ({"min_marks": 90, "max_marks": 70}, {"min_marks": "bad"}):
            with self.subTest(params=params):
                self.assertEqual(self.client.get(self.collection, params).status_code, 400)

    def test_create_normalizes_name_and_computes_result(self):
        response = self.client.post(self.collection, self.payload, format="json")
        self.assertEqual(response.status_code, 201)
        data = response.data["student"]
        self.assertEqual(data["name"], "Asha Shah")
        self.assertEqual(data["result"], "Pass")
        self.assertNotIn("email", data)
        row = Student.objects.get(pk=data["id"])
        self.assertEqual(row.email, "asha@example.com")
        self.assertIsNone(row.user_id)

    def test_invalid_input_does_not_create_a_student(self):
        for field, value in (
            ("marks", -1), ("marks", 101), ("age", 0), ("name", " A "),
            ("email", "invalid"), ("email", self.student.email)
        ):
            with self.subTest(field=field, value=value):
                payload = {**self.payload, field: value}
                response = self.client.post(self.collection, payload, format="json")
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.data)
        self.assertEqual(Student.objects.count(), 2)

    def test_detail_and_missing_id(self):
        response = self.client.get(self.detail)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], self.student.pk)
        missing = reverse("student_detail_api", kwargs={"pk": self.other.pk + 100})
        self.assertEqual(self.client.get(missing).status_code, 404)

    def test_put_requires_all_fields_and_updates_same_row(self):
        bad = self.client.put(self.detail, {"marks": 100}, format="json")
        self.assertEqual(bad.status_code, 400)
        self.assertIn("email", bad.data)
        payload = {**self.payload, "email": self.student.email}
        response = self.client.put(self.detail, payload, format="json")
        self.assertEqual(response.status_code, 200)
        self.student.refresh_from_db()
        self.assertEqual(self.student.name, "Asha Shah")
        self.assertEqual(self.student.user_id, self.learner.pk)
        self.assertEqual(Student.objects.count(), 2)

    def test_patch_preserves_the_account_and_ignores_calculated_fields(self):
        response = self.client.patch(self.detail, {
            "marks": 34, "user": self.unlinked.pk, "result": "Pass", "id": 4567
        }, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["result"], "Fail")
        self.student.refresh_from_db()
        self.assertEqual(self.student.user_id, self.learner.pk)
        self.assertEqual(self.student.marks, 34)
        self.assertEqual(self.student.name, "Gautam")

    def test_invalid_patch_leaves_record_intact(self):
        response = self.client.patch(self.detail, {"marks": 120}, format="json")
        self.assertEqual(response.status_code, 400)
        self.student.refresh_from_db()
        self.assertEqual(self.student.marks, 85)

    def test_delete_retains_login_account(self):
        response = self.client.delete(self.detail)
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.content, b"")
        self.assertFalse(Student.objects.filter(pk=self.student.pk).exists())
        self.assertTrue(get_user_model().objects.filter(pk=self.learner.pk).exists())

    def test_student_can_only_read_own_profile(self):
        self.client.force_authenticate(user=self.learner)
        response = self.client.get(self.profile, {"id": self.other.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["username"], "learner")
        self.assertEqual(response.data["student"]["id"], self.student.pk)
        self.assertNotIn("email", response.data["student"])
        self.assertEqual(self.client.get(self.collection).status_code, 403)
        self.assertEqual(self.client.get(self.detail).status_code, 403)

    def test_account_without_a_profile_gets_404(self):
        self.client.force_authenticate(user=self.unlinked)
        self.assertEqual(self.client.get(self.profile).status_code, 404)

    def test_view_only_permission_cannot_modify_students(self):
        self.client.force_authenticate(user=self.viewer)
        self.assertEqual(self.client.get(self.collection).status_code, 200)
        self.assertEqual(self.client.post(self.collection, self.payload, format="json").status_code, 403)
        self.assertEqual(self.client.put(self.detail, self.payload, format="json").status_code, 403)
        self.assertEqual(self.client.patch(self.detail, {"marks": 90}, format="json").status_code, 403)
        self.assertEqual(self.client.delete(self.detail).status_code, 403)

    def test_postman_basic_authentication(self):
        from base64 import b64encode
        from secrets import token_urlsafe
        from rest_framework.test import APIClient

        # Generate credentials only for this test database.
        password = token_urlsafe(24)
        self.manager.set_password(password)
        self.manager.save(update_fields=["password"])
        token = b64encode(f"manager:{password}".encode()).decode()
        client = APIClient(enforce_csrf_checks=True)
        client.credentials(HTTP_AUTHORIZATION="Basic " + token)
        response = client.post(self.collection, self.payload, format="json")
        self.assertEqual(response.status_code, 201)

    def test_browser_session_requires_csrf_on_writes(self):
        from secrets import token_urlsafe
        from django.conf import settings
        from rest_framework.test import APIClient

        password = token_urlsafe(24)
        self.manager.set_password(password)
        self.manager.save(update_fields=["password"])
        client = APIClient(enforce_csrf_checks=True)
        self.assertTrue(client.login(username="manager", password=password))
        rejected = client.post(self.collection, self.payload, format="json")
        self.assertEqual(rejected.status_code, 403)

        # The admin login form sets a CSRF cookie in the standard Django setup.
        client.get(reverse("admin:login"))
        csrf = client.cookies[settings.CSRF_COOKIE_NAME].value
        created = client.post(
            self.collection, self.payload, format="json", HTTP_X_CSRFTOKEN=csrf
        )
        self.assertEqual(created.status_code, 201)
