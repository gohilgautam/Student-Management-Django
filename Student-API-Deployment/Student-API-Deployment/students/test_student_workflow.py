"""Django lesson 18. Run from the folder containing manage.py.

    python manage.py test students.test_student_workflow -v 2

Uses the Student Management project's commands, serializer and v1 URLs.
All test records live in Django's test database. Signal receivers are temporary.
"""
from io import StringIO
from secrets import token_urlsafe
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, transaction
from django.db.models.signals import post_delete, post_save, pre_delete, pre_save
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from rest_framework.test import APITestCase

from .models import Student
from .serializers import StudentSerializer


class DemoCommandTests(TestCase):
    def test_create_three_students(self):
        # Arrange: capture what the command would print in the terminal.
        out = StringIO()

        # Act: run the existing management command inside the test process.
        call_command("create_students", "3", stdout=out, no_color=True)

        # Assert: check both the saved records and the printed summary.
        self.assertEqual(Student.objects.count(), 3)
        self.assertIn("Created: 3 | Skipped: 0", out.getvalue())

    def test_repeat_preserves_a_manual_correction(self):
        call_command("create_students", "3", stdout=StringIO())
        student = Student.objects.get(email="demo-1@example.test")
        student.marks = 95
        student.save(update_fields=["marks"])

        out = StringIO()
        call_command("create_students", "3", stdout=out, no_color=True)
        student.refresh_from_db()

        self.assertEqual(Student.objects.count(), 3)
        self.assertEqual(student.marks, 95)
        self.assertIn("Created: 0 | Skipped: 3", out.getvalue())

    def test_growing_from_three_to_five_adds_two(self):
        call_command("create_students", "3", stdout=StringIO())
        out = StringIO()
        call_command("create_students", "5", stdout=out, no_color=True)
        self.assertIn("Created: 2 | Skipped: 3", out.getvalue())
        self.assertEqual(Student.objects.count(), 5)
        self.assertEqual(Student.objects.get(email="demo-5@example.test").marks, 100)

    def test_invalid_counts_leave_no_rows(self):
        for count in ("-1", "0", "1001"):
            with self.subTest(count=count):
                with self.assertRaises(CommandError):
                    call_command("create_students", count, stdout=StringIO())
                self.assertFalse(Student.objects.exists())

    def test_failure_on_second_record_rolls_back_the_first(self):
        # Save the first row normally. Fail just before the second insert.
        original = Student.objects.get_or_create

        def fail_second(**kwargs):
            if kwargs["email"] == "demo-2@example.test":
                raise IntegrityError("Simulated insert failure")
            return original(**kwargs)

        with patch.object(Student.objects, "get_or_create", side_effect=fail_second):
            with self.assertRaisesRegex(IntegrityError, "Simulated insert failure"):
                call_command("create_students", "3", stdout=StringIO())
        self.assertFalse(Student.objects.exists())

    def test_course_report_uses_only_python_students(self):
        call_command("create_students", "5", stdout=StringIO())
        report = StringIO()
        call_command("student_report", "--course", "python", stdout=report)
        # Demo students 1, 3 and 5 scored 20, 60 and 100.
        self.assertEqual(report.getvalue().splitlines(), [
            "Total: 3", "Passed: 2", "Failed: 1", "Average marks: 60.00",
        ])


class ResultTests(SimpleTestCase):
    def test_pass_boundary(self):
        # These unsaved model instances need no database.
        for marks, expected in [(34, "Fail"), (35, "Pass"), (36, "Pass")]:
            with self.subTest(marks=marks):
                student = Student(marks=marks)
                self.assertEqual(StudentSerializer(student).data["result"], expected)

    def test_marks_limits(self):
        # PATCH-style validation only checks the field we supply.
        for marks in (-1, 0, 100, 101):
            with self.subTest(marks=marks):
                serializer = StudentSerializer(
                    Student(marks=50), data={"marks": marks}, partial=True,
                )
                self.assertEqual(serializer.is_valid(), marks in (0, 100))
                if marks in (-1, 101):
                    self.assertIn("marks", serializer.errors)


class StudentModelTests(TestCase):
    def test_duplicate_email_is_rejected_by_the_database(self):
        call_command("create_students", "1", stdout=StringIO())
        student = Student.objects.get()
        self.assertEqual(str(student), "Demo Student 1")
        # The inner atomic block rolls back the failed insert, so the next
        # query can still run inside TestCase's outer transaction.
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Student.objects.create(
                    name="Another student", email=student.email,
                    age=21, course="Django", marks=70,
                )
        self.assertEqual(Student.objects.count(), 1)

    def test_signal_order_for_create_repeat_update_and_delete(self):
        events = []
        names = {
            pre_save: "pre_save", post_save: "post_save",
            pre_delete: "pre_delete", post_delete: "post_delete",
        }

        def record(sender, signal, instance, **kwargs):
            events.append((names[signal], kwargs.get("created")))

        for signal in names:
            signal.connect(record, sender=Student, weak=False)
            self.addCleanup(signal.disconnect, record, sender=Student)

        call_command("create_students", "1", stdout=StringIO())
        self.assertEqual(events, [("pre_save", None), ("post_save", True)])

        events.clear()
        call_command("create_students", "1", stdout=StringIO())
        self.assertEqual(events, [])  # Existing record needs no save.

        student = Student.objects.get()
        student.marks = 35
        student.save(update_fields=["marks"])
        self.assertEqual(events, [("pre_save", None), ("post_save", False)])

        events.clear()
        student.delete()
        self.assertEqual(events, [("pre_delete", None), ("post_delete", None)])
        self.assertFalse(Student.objects.exists())


class StudentAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("create_students", "1", stdout=StringIO())
        cls.student = Student.objects.get()
        cls.password = token_urlsafe(24)
        User = get_user_model()
        cls.learner = User.objects.create_user(username="learner", password=cls.password)
        # The command creates academic records only. Link one login for /me/.
        cls.student.user = cls.learner
        cls.student.save(update_fields=["user"])
        cls.teacher = User.objects.create_user(username="teacher")
        permissions = Permission.objects.filter(
            content_type__app_label="students", content_type__model="student",
            codename__in=["view_student", "add_student", "change_student"],
        )
        cls.teacher.user_permissions.set(permissions)
        cls.detail = reverse("school:student-detail", args=[cls.student.pk])

    def test_guest_cannot_view_student(self):
        response = self.client.get(self.detail)
        self.assertEqual(response.status_code, 401)

    def test_learner_cannot_change_own_marks(self):
        self.client.force_authenticate(user=self.learner)
        response = self.client.patch(self.detail, {"marks": 100}, format="json")
        self.assertEqual(response.status_code, 403)
        self.student.refresh_from_db()
        self.assertEqual(self.student.marks, 20)

    def test_teacher_can_correct_marks_to_pass(self):
        self.client.force_authenticate(user=self.teacher)
        response = self.client.patch(self.detail, {"marks": 35}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["result"], "Pass")
        self.assertNotIn("email", response.data)
        self.student.refresh_from_db()
        self.assertEqual(self.student.marks, 35)

    def test_invalid_marks_do_not_replace_saved_marks(self):
        self.client.force_authenticate(user=self.teacher)
        response = self.client.patch(self.detail, {"marks": 101}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("marks", response.data)
        self.student.refresh_from_db()
        self.assertEqual(self.student.marks, 20)

    def test_login_and_read_linked_profile_with_jwt(self):
        login = self.client.post(
            reverse("student_auth:login"),
            {"username": self.learner.username, "password": self.password},
            format="json",
        )
        self.assertEqual(login.status_code, 200)
        self.assertIn("refresh", login.data)
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + login.data["access"])
        response = self.client.get(reverse("school:student-me"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["student"]["id"], self.student.pk)
        self.assertNotIn("email", response.data["student"])
