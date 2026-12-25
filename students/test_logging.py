from django.contrib.auth import get_user_model
from django.db import transaction
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Student
from .services import complete_course


@override_settings(
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
    CACHES={"default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "logging-tests",
    }},
)
class LoggingTests(TestCase):
    def test_committed_student_events_are_logged_once_without_personal_details(self):
        teacher = get_user_model().objects.create_user("teacher")
        with self.assertLogs("students", level="INFO") as logs:
            with self.captureOnCommitCallbacks(execute=True):
                student = Student.objects.create(
                    name="Private Name", email="private@example.test", age=20,
                    course="Python", marks=70, assigned_teacher=teacher,
                )
                student_id = student.pk
                student.update_assigned_marks(teacher, 82)
                complete_course(student)
                complete_course(student)
                student.delete()
                self.assertEqual(logs.records, [])

        self.assertEqual([record.getMessage() for record in logs.records], [
            f"student action={action} student_id={student_id}"
            for action in ("CREATED", "UPDATED", "COURSE_COMPLETED", "DELETED")
        ])

    def test_rolled_back_student_creation_is_not_logged(self):
        with self.assertNoLogs("students", level="INFO"):
            with self.captureOnCommitCallbacks(execute=True):
                with transaction.atomic():
                    Student.objects.create(
                        name="Test", email="test@example.test", age=20, course="Python", marks=70,
                    )
                    transaction.set_rollback(True)

    def test_session_login_and_logout_log_only_user_id_and_event(self):
        user = get_user_model().objects.create_user("private-user")
        with self.assertLogs("students", level="INFO") as logs:
            with self.captureOnCommitCallbacks(execute=True):
                self.client.force_login(user)
                self.client.logout()

        self.assertEqual([record.getMessage() for record in logs.records], [
            f"auth action=LOGIN method=SESSION user_id={user.pk}",
            f"auth action=LOGOUT method=SESSION user_id={user.pk}",
        ])

    def test_failed_jwt_login_warns_without_credentials(self):
        with self.assertLogs("students", level="WARNING") as logs:
            response = self.client.post(
                reverse("jwt:login"), {"username": "private-user", "password": "private-password"},
            )
        self.assertEqual(response.status_code, 401)
        self.assertEqual([record.getMessage() for record in logs.records], [
            "auth action=LOGIN_FAILED view=jwt:login",
        ])
