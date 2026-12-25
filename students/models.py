from secrets import token_hex

from django.conf import settings
from django.db import models, transaction


def generate_registration_code():
    return f"STU-{token_hex(8).upper()}"


class Student(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL
    )
    assigned_teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="assigned_students",
        limit_choices_to={"is_active": True, "groups__name": "Teacher"},
    )
    registration_code = models.CharField(
        max_length=20, default=generate_registration_code, unique=True, editable=False
    )
    name = models.CharField(max_length=100)
    email = models.EmailField(unique=True)
    age = models.PositiveIntegerField()
    course = models.CharField(max_length=100)
    courses = models.ManyToManyField("Course", related_name="students", blank=True)
    marks = models.PositiveIntegerField()

    def __str__(self):
        return self.name

    @transaction.atomic
    def update_assigned_marks(self, teacher, marks):
        # Check the assignment at write time in case the roster has changed.
        updated = Student.objects.filter(pk=self.pk, assigned_teacher_id=teacher.pk).update(marks=marks)
        if updated:
            self.marks = marks
            # QuerySet.update() skips the post_save activity handler.
            ActivityLog.objects.create(student_id=self.pk, student_name=self.name, action="UPDATED")
        return bool(updated)


class Teacher(models.Model):
    name = models.CharField(max_length=100)
    email = models.EmailField(unique=True)

    def __str__(self):
        return self.name


class Course(models.Model):
    name = models.CharField(max_length=100, unique=True)
    teacher = models.ForeignKey(
        Teacher, related_name="courses", null=True, blank=True, on_delete=models.SET_NULL
    )

    def __str__(self):
        return self.name


class ActivityLog(models.Model):
    student_id = models.PositiveBigIntegerField()
    student_name = models.CharField(max_length=100)
    action = models.CharField(max_length=20, choices=[
        ("CREATED", "Created"),
        ("UPDATED", "Updated"),
        ("DELETED", "Deleted"),
        ("COURSE_COMPLETED", "Course completed"),
    ])
    course_name = models.CharField(max_length=100, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-timestamp"]
        constraints = [
            models.UniqueConstraint(
                fields=["student_id", "course_name"],
                condition=models.Q(action="COURSE_COMPLETED"),
                name="unique_student_course_completion",
            )
        ]


class Profile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile"
    )
    created_at = models.DateTimeField(auto_now_add=True)


class LoginHistory(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="login_history"
    )
    username = models.CharField(max_length=150)
    action = models.CharField(max_length=6, choices=[("LOGIN", "Login"), ("LOGOUT", "Logout")])
    method = models.CharField(max_length=7, choices=[("SESSION", "Session"), ("JWT", "JWT")])
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-timestamp", "-pk"]
        verbose_name_plural = "Login history"

    @classmethod
    def record(cls, user, action, method):
        return cls.objects.create(
            user=user, username=user.get_username(), action=action, method=method
        )
