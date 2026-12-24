"""Topic 14. Run python manage.py test students.test_permissions -v 2."""
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.urls import resolve, reverse
from rest_framework.test import APITestCase

from .models import Student
from .permission_views import StudentViewSet
from .permissions import IsOwnStudentProfile


class StudentPermissionTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        # Django creates these records in the test database only.
        User = get_user_model()
        cls.owner = User.objects.create_user(username="student1")
        cls.other = User.objects.create_user(username="student2")
        cls.unlinked = User.objects.create_user(username="unlinked")
        cls.teacher = User.objects.create_user(username="teacher")
        cls.admin = User.objects.create_user(username="admin", is_staff=True, is_superuser=True)
        cls.staff = User.objects.create_user(username="staff", is_staff=True)

        perms = Permission.objects.filter(
            content_type__app_label="students", content_type__model="student"
        )
        teacher_group, _ = Group.objects.get_or_create(name="Teacher")
        teacher_group.permissions.set(perms.filter(
            codename__in=["view_student", "add_student", "change_student"]
        ))
        cls.teacher.groups.add(teacher_group)
        cls.student = Student.objects.create(
            user=cls.owner, name="Asha", age=21, course="Python",
            marks=85, email="asha@example.com",
        )
        cls.second = Student.objects.create(
            user=cls.other, name="Dev", age=22, course="Django",
            marks=70, email="dev@example.com",
        )
        cls.collection = reverse("school:student-list")
        cls.detail = reverse("school:student-detail", args=[cls.student.pk])
        cls.profile = reverse("school:student-me")
        cls.summary = reverse("school:student-summary")
        cls.result = reverse("school:student-result", args=[cls.student.pk])
        cls.payload = {
            "name": "Priya", "age": 22, "email": "priya@example.com",
            "course": "Python", "marks": 92,
        }

    def test_topic_14_is_active(self):
        self.assertIs(resolve(self.collection).func.cls, StudentViewSet)

    def test_guest_cannot_access_private_endpoints(self):
        for url in (self.collection, self.detail, self.profile, self.summary, self.result):
            with self.subTest(url=url):
                self.assertIn(self.client.get(url).status_code, (401, 403))

    def test_student_cannot_switch_profiles_with_query_parameters(self):
        self.client.force_authenticate(self.owner)
        response = self.client.get(self.profile, {"id": self.second.pk, "user": self.other.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["student"]["id"], self.student.pk)
        self.assertNotIn("email", response.data["student"])

    def test_object_permission_is_enforced_even_if_lookup_returns_wrong_record(self):
        self.client.force_authenticate(self.owner)
        with patch("students.permission_views.get_object_or_404", return_value=self.second):
            response = self.client.get(self.profile)
        self.assertEqual(response.status_code, 403)

    def test_ownership_does_not_allow_writes(self):
        request = SimpleNamespace(method="PATCH", user=self.owner)
        self.assertFalse(IsOwnStudentProfile().has_object_permission(request, None, self.student))
        self.client.force_authenticate(self.owner)
        response = self.client.patch(self.detail, {"marks": 100}, format="json")
        self.assertEqual(response.status_code, 403)
        self.student.refresh_from_db()
        self.assertEqual(self.student.marks, 85)

    def test_missing_profile_returns_404(self):
        self.client.force_authenticate(self.unlinked)
        self.assertEqual(self.client.get(self.profile).status_code, 404)

    def test_student_cannot_read_management_data(self):
        self.client.force_authenticate(self.owner)
        for url in (self.collection, self.detail, self.result, self.summary, reverse("school:course-list")):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.get(self.collection, {"min_marks": -1}).status_code, 403)

    def test_staff_alone_is_insufficient(self):
        self.client.force_authenticate(self.staff)
        self.assertEqual(self.client.get(self.collection).status_code, 403)
        self.assertEqual(self.client.delete(self.detail).status_code, 403)

    def test_change_permission_alone_is_insufficient(self):
        self.staff.user_permissions.add(Permission.objects.get(
            content_type__app_label="students", codename="change_student"
        ))
        self.client.force_authenticate(self.staff)
        self.assertEqual(self.client.patch(self.detail, {"marks": 90}, format="json").status_code, 403)

    def test_teacher_can_create_read_and_edit(self):
        self.client.force_authenticate(self.teacher)
        self.assertEqual(self.client.post(self.collection, self.payload, format="json").status_code, 201)
        self.assertEqual(self.client.get(self.summary).status_code, 200)
        self.assertEqual(self.client.get(self.result).status_code, 200)
        data = {"marks": 96, "user": self.other.pk}
        self.assertEqual(self.client.patch(self.detail, data, format="json").status_code, 200)
        self.student.refresh_from_db()
        self.assertEqual(self.student.marks, 96)
        self.assertEqual(self.student.user_id, self.owner.pk)

    def test_teacher_cannot_delete_or_list_user_accounts(self):
        self.client.force_authenticate(self.teacher)
        self.assertEqual(self.client.delete(self.detail).status_code, 403)
        self.assertTrue(Student.objects.filter(pk=self.student.pk).exists())
        self.assertEqual(self.client.get(reverse("school:teacher-list")).status_code, 403)

    def test_superuser_can_delete_student_but_login_survives(self):
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.delete(self.detail).status_code, 204)
        self.assertFalse(Student.objects.filter(pk=self.student.pk).exists())
        self.assertTrue(get_user_model().objects.filter(pk=self.owner.pk).exists())

    def test_inactive_account_denied_even_if_forced_authenticated(self):
        self.teacher.is_active = False
        self.client.force_authenticate(self.teacher)
        self.assertEqual(self.client.get(self.collection).status_code, 403)
        self.assertEqual(self.client.get(self.profile).status_code, 403)
