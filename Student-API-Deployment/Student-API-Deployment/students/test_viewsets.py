"""Run with: python manage.py test students.test_student_api students.test_viewsets"""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.urls import resolve, reverse
from rest_framework.test import APITestCase

from .models import Student
from .student_viewsets import StudentViewSet


class StudentViewSetTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.reader = User.objects.create_user(username="teacher")
        cls.learner = User.objects.create_user(username="learner")
        cls.permissions = Permission.objects.filter(
            content_type__app_label="students", content_type__model="student",
        )
        cls.reader.user_permissions.add(cls.permissions.get(codename="view_student"))
        for name, course, marks in [
            ("Asha", "Python", 85),
            ("Ravi", "Python", 90),
            ("Priya", "Django", 0),
        ]:
            Student.objects.create(
                name=name, course=course, marks=marks,
                email=f"{name.lower()}@example.com", age=21,
                user=cls.learner if name == "Asha" else None,
            )

    def setUp(self):
        self.client.force_authenticate(self.reader)
        self.summary = reverse("student-summary")

    def test_existing_url_names_use_the_viewset(self):
        for name, kwargs, url in [
            ("students_api", {}, "/api/students/"),
            ("student_detail_api", {"pk": 1}, "/api/students/1/"),
            ("my_profile_api", {}, "/api/students/me/"),
            ("student-summary", {}, "/api/students/summary/"),
        ]:
            with self.subTest(name=name):
                self.assertEqual(reverse(name, kwargs=kwargs), url)
                self.assertIs(resolve(url).func.cls, StudentViewSet)

    def test_summary_uses_list_filters(self):
        response = self.client.get(self.summary, {"course": "python", "min_marks": 80})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "count": 2, "average_marks": 87.5, "highest_marks": 90, "lowest_marks": 85,
        })

    def test_zero_score_is_included(self):
        data = self.client.get(self.summary, {"max_marks": "0"}).json()
        self.assertEqual(data["count"], 1)
        self.assertEqual(data["average_marks"], 0)

    def test_empty_summary_distinguishes_no_rows_from_zero_marks(self):
        data = self.client.get(self.summary, {"min_marks": 100}).json()
        self.assertEqual(data, {
            "count": 0, "average_marks": None, "highest_marks": None, "lowest_marks": None,
        })

    def test_invalid_range_returns_400(self):
        response = self.client.get(self.summary, {"min_marks": 99, "max_marks": 11})
        self.assertEqual(response.status_code, 400)
        self.assertIn("max_marks", response.json())

    def test_summary_is_restricted_even_when_me_is_available(self):
        self.client.force_authenticate(self.learner)
        self.assertEqual(self.client.get(reverse("my_profile_api")).status_code, 200)
        self.assertEqual(self.client.get(self.summary).status_code, 403)
        self.client.force_authenticate(user=None)
        self.assertIn(self.client.get(self.summary).status_code, (401, 403))

    def test_custom_actions_do_not_accept_post(self):
        for url in (self.summary, reverse("my_profile_api")):
            with self.subTest(url=url):
                self.assertEqual(self.client.post(url, {}, format="json").status_code, 405)

    def test_teacher_can_edit_without_permission_to_delete(self):
        self.reader.user_permissions.add(self.permissions.get(codename="change_student"))
        student = Student.objects.get(user=self.learner)
        detail = reverse("student_detail_api", kwargs={"pk": student.pk})
        self.assertEqual(self.client.patch(detail, {"marks": 98}, format="json").status_code, 200)
        self.assertEqual(self.client.delete(detail).status_code, 403)
        student.refresh_from_db()
        self.assertEqual(student.marks, 98)
