"""Test the generic endpoints after including students.generic_urls under api/generic/."""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.urls import reverse
from rest_framework.test import APITestCase

from .models import Student


class GenericStudentTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.manager = User.objects.create_user(username="manager")
        cls.learner = User.objects.create_user(username="learner")
        cls.reader = User.objects.create_user(username="reader")
        permissions = Permission.objects.filter(
            content_type__app_label="students", content_type__model="student"
        )
        cls.manager.user_permissions.add(*permissions)
        cls.reader.user_permissions.add(permissions.get(codename="view_student"))
        cls.student = Student.objects.create(
            user=cls.learner, name="Asha", age=22, email="asha@example.com",
            course="Python", marks=85,
        )
        cls.other = Student.objects.create(
            name="Ravi", age=23, email="ravi@example.com", course="Java", marks=0,
        )
        cls.collection = reverse("generic_students:students_api")
        cls.detail = reverse("generic_students:student_detail_api", args=[cls.student.pk])
        cls.profile = reverse("generic_students:my_profile_api")
        cls.summary = reverse("generic_students:student-summary")
        cls.payload = {
            "name": "Neha", "email": "neha@example.com",
            "age": 22, "course": "Django", "marks": 35,
        }

    def setUp(self):
        self.client.force_authenticate(self.manager)

    def test_anonymous_access_denied(self):
        self.client.force_authenticate(None)
        for url in (self.collection, self.detail, self.profile, self.summary):
            with self.subTest(url=url):
                self.assertIn(self.client.get(url).status_code, (401, 403))

    def test_student_gets_only_own_profile(self):
        self.client.force_authenticate(self.learner)
        response = self.client.get(self.profile, {"id": self.other.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["student"]["id"], self.student.pk)
        for url in (self.collection, self.detail, self.summary):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)

    def test_list_and_summary_share_filters(self):
        params = {"course": "python", "name": "ash", "min_marks": 80}
        data = self.client.get(self.collection, params).json()
        self.assertEqual(data["count"], 1)
        self.assertNotIn("email", data["students"][0])
        self.assertEqual(self.client.get(self.summary, params).json(), {
            "count": 1, "average_marks": 85.0, "highest_marks": 85, "lowest_marks": 85,
        })
        self.assertEqual(self.client.get(self.summary, {"max_marks": 0}).json()["count"], 1)

    def test_bad_range_is_rejected(self):
        for url in (self.summary, self.collection):
            response = self.client.get(url, {"min_marks": 90, "max_marks": 70})
            self.assertEqual(response.status_code, 400)

    def test_create_and_retrieve(self):
        response = self.client.post(self.collection, self.payload, format="json")
        self.assertEqual(response.status_code, 201)
        student = response.json()["student"]
        self.assertEqual(student["result"], "Pass")
        url = reverse("generic_students:student_detail_api", args=[student["id"]])
        self.assertEqual(self.client.get(url).json(), student)
        self.assertEqual(self.client.post(self.collection, self.payload, format="json").status_code, 400)

    def test_put_requires_all_fields_and_patch_accepts_one(self):
        data = {"marks": 34}
        self.assertEqual(self.client.put(self.detail, data, format="json").status_code, 400)
        response = self.client.patch(self.detail, data, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["result"], "Fail")
        self.assertEqual(response.data["name"], self.student.name)
        self.assertEqual(self.client.put(self.detail, self.payload, format="json").status_code, 200)
        self.student.refresh_from_db()
        self.assertEqual(self.student.user_id, self.learner.pk)

    def test_invalid_marks_do_not_change_record(self):
        response = self.client.patch(self.detail, {"marks": 101}, format="json")
        self.assertEqual(response.status_code, 400)
        self.student.refresh_from_db()
        self.assertEqual(self.student.marks, 85)

    def test_delete_leaves_user_intact(self):
        self.assertEqual(self.client.delete(self.detail).status_code, 204)
        self.assertEqual(self.client.get(self.detail).status_code, 404)
        self.assertTrue(get_user_model().objects.filter(pk=self.learner.pk).exists())

    def test_read_only_account_cannot_write(self):
        self.client.force_authenticate(self.reader)
        self.assertEqual(self.client.get(self.collection).status_code, 200)
        for method, url in (("post", self.collection), ("put", self.detail),
                            ("patch", self.detail), ("delete", self.detail)):
            with self.subTest(method=method):
                response = getattr(self.client, method)(url, self.payload, format="json")
                self.assertEqual(response.status_code, 403)

    def test_get_responses_match_the_topic_12_viewset(self):
        """Compare both versions when the Topic 12 routes are also mounted."""
        from django.urls import Resolver404, resolve

        try:
            view = resolve("/api/students/").func
        except Resolver404:
            self.skipTest("The original student collection is not mounted.")
        if getattr(getattr(view, "cls", None), "__name__", "") != "StudentViewSet":
            self.skipTest("The Topic 12 ViewSet is not mounted.")

        paths = (
            "", "?min_marks=80", "me/", "summary/", "summary/?course=Python",
            "summary/?min_marks=99&max_marks=40", f"{self.student.pk}/", "9999/",
        )
        for account in (self.reader, self.learner, None):
            self.client.force_authenticate(user=account)
            for suffix in paths:
                with self.subTest(account=account, suffix=suffix):
                    original = self.client.get("/api/students/" + suffix)
                    generic = self.client.get(self.collection + suffix)
                    self.assertEqual(original.status_code, generic.status_code)
                    self.assertEqual(original.json(), generic.json())
