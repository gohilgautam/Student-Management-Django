"""Run with python manage.py test students.test_routers -v 2."""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.urls import NoReverseMatch, Resolver404, resolve, reverse
from rest_framework.routers import SimpleRouter
from rest_framework.test import APITestCase

from .models import Student
from .router_views import StudentViewSet

User = get_user_model()


class SchoolRouterTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.manager = User.objects.create_user(username="manager")
        cls.learner = User.objects.create_user(username="learner")
        cls.teacher = User.objects.create_user(
            username="teacher", first_name="Asha", last_name="Shah"
        )
        inactive = User.objects.create_user(username="inactive", is_active=False)
        group, _ = Group.objects.get_or_create(name="Teacher")
        group.user_set.add(cls.teacher, inactive)
        student_perms = Permission.objects.filter(
            content_type__app_label="students", content_type__model="student"
        )
        cls.manager.user_permissions.add(*student_perms)
        cls.teacher.user_permissions.add(student_perms.get(codename="view_student"))
        cls.manager.user_permissions.add(Permission.objects.get(
            content_type__app_label=User._meta.app_label,
            codename="view_" + User._meta.model_name,
        ))
        cls.student = Student.objects.create(
            user=cls.learner, name="Gautam", age=22, course="Python",
            email="gautam@example.com", marks=85,
        )
        Student.objects.create(name="Priya", age=21, course="Python",
                               email="priya@example.com", marks=90)
        Student.objects.create(name="Ravi", age=23, course="Django",
                               email="ravi@example.com", marks=34)

    def setUp(self):
        self.client.force_authenticate(self.manager)

    def test_url_names_and_integer_ids(self):
        for name, path, kwargs in (
            ("api-root", "", {}),
            ("student-list", "students/", {}),
            ("student-detail", "students/7/", {"pk": 7}),
            ("student-me", "students/me/", {}),
            ("student-summary", "students/summary/", {}),
            ("student-result", "students/7/exam-result/", {"pk": 7}),
            ("course-list", "courses/", {}),
            ("teacher-list", "teachers/", {}),
            ("teacher-detail", "teachers/3/", {"pk": 3}),
        ):
            with self.subTest(name=name):
                url = reverse("school:" + name, kwargs=kwargs)
                self.assertEqual(url, "/api/v1/" + path)
                match = resolve(url)
                self.assertEqual(match.kwargs, kwargs)
                self.assertEqual(match.view_name, "school:" + name)
        with self.assertRaises(Resolver404):
            resolve("/api/v1/students/abc/")

    def test_root_lists_collection_links(self):
        root = self.client.get(reverse("school:api-root"))
        self.assertEqual(root.status_code, 200)
        self.assertEqual(root.json(), {
            key: f"http://testserver/api/v1/{key}/"
            for key in ["students", "courses", "teachers"]
        })

    def test_method_to_action_map(self):
        cases = [
            ("students/", {"get": "list", "post": "create"}),
            ("students/7/", {"get": "retrieve", "patch": "partial_update",
                             "put": "update", "delete": "destroy"}),
            ("students/7/exam-result/", {"get": "exam_result"}),
        ]
        for suffix, expected in cases:
            actions = resolve("/api/v1/" + suffix).func.actions
            for method, action_name in expected.items():
                self.assertEqual(actions[method], action_name)

    def test_student_crud(self):
        payload = {"name": "Neha", "email": "neha@example.com",
                   "age": 21, "course": "Django", "marks": 35}
        response = self.client.post(reverse("school:student-list"), payload, format="json")
        self.assertEqual(response.status_code, 201)
        row = response.json()["student"]
        self.assertNotIn("email", row)
        detail = reverse("school:student-detail", kwargs={"pk": row["id"]})
        self.assertEqual(self.client.get(detail).json(), row)
        self.assertEqual(self.client.put(detail, payload, format="json").status_code, 200)
        update = self.client.patch(detail, {"marks": 34}, format="json")
        self.assertEqual(update.json()["result"], "Fail")
        self.assertEqual(self.client.delete(detail).status_code, 204)
        self.assertEqual(self.client.get(detail).status_code, 404)

    def test_detail_result_and_read_only_access(self):
        url = reverse("school:student-result", args=[self.student.pk])
        self.client.force_authenticate(self.teacher)
        self.assertEqual(self.client.get(url).json(), {
            "id": self.student.pk, "marks": 85, "result": "Pass"
        })
        self.assertEqual(self.client.post(url, {}, format="json").status_code, 405)
        self.assertEqual(self.client.delete(reverse(
            "school:student-detail", args=[self.student.pk]
        )).status_code, 403)
        self.client.force_authenticate(self.learner)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_filters_and_summary(self):
        params = {"course": "Python", "min_marks": 85}
        response = self.client.get(reverse("school:student-list"), params)
        self.assertEqual(response.json()["count"], 2)
        summary = self.client.get(reverse("school:student-summary"), params)
        self.assertEqual(summary.json()["average_marks"], 87.5)
        invalid = self.client.get(reverse("school:student-list"), {"min_marks": 102})
        self.assertEqual(invalid.status_code, 400)

    def test_json_suffixes_for_collections_details_and_actions(self):
        for suffix in ("students", "courses", "teachers", "students/summary",
                       f"students/{self.student.pk}", f"students/{self.student.pk}/exam-result",
                       f"teachers/{self.teacher.pk}"):
            with self.subTest(suffix=suffix):
                url = "/api/v1/" + suffix
                response = self.client.get(url + ".json")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json(), self.client.get(url + "/").json())

    def test_me_only_shows_the_linked_account(self):
        self.client.force_authenticate(self.learner)
        response = self.client.get("/api/v1/students/me.json", {"id": 9999})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["student"]["id"], self.student.pk)
        self.assertEqual(response.json(), self.client.get("/api/v1/students/me/").json())
        for path in ("students/", "students/summary/", "teachers/", "courses/"):
            self.assertEqual(self.client.get("/api/v1/" + path).status_code, 403)

    def test_course_list_has_no_detail_or_create(self):
        url = reverse("school:course-list")
        self.assertEqual(self.client.get(url).json(), [
            {"course": "Django", "student_count": 1},
            {"course": "Python", "student_count": 2},
        ])
        self.assertEqual(self.client.post(url, {}, format="json").status_code, 405)
        self.assertEqual(self.client.get(url + "7/").status_code, 404)
        with self.assertRaises(NoReverseMatch):
            reverse("school:course-detail", args=[7])

    def test_teacher_directory_is_limited_and_read_only(self):
        url = reverse("school:teacher-list")
        row = {"id": self.teacher.pk, "first_name": "Asha", "last_name": "Shah"}
        self.assertEqual(self.client.get(url).json(), [row])
        self.assertEqual(self.client.get(url + f"{self.teacher.pk}/").json(), row)
        self.assertEqual(self.client.get(url + f"{self.learner.pk}/").status_code, 404)
        self.assertEqual(self.client.post(url, {}, format="json").status_code, 405)
        self.client.force_authenticate(self.teacher)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_anonymous_cannot_read_records(self):
        self.client.force_authenticate(None)
        for path in ("students/", "students/me/", "students/summary/", "teachers/", "courses/"):
            self.assertIn(self.client.get("/api/v1/" + path).status_code, (401, 403))

    def test_simple_router_has_no_root_or_suffix(self):
        simple = SimpleRouter(use_regex_path=False)
        simple.register("students", StudentViewSet, basename="student")
        self.assertEqual({pattern.name for pattern in simple.urls}, {
            "student-list", "student-detail", "student-me", "student-summary", "student-result"
        })
        self.assertEqual(len(simple.urls), 5)
