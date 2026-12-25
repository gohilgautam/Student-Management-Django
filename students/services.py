from django.contrib.auth import get_user_model
from rest_framework.permissions import SAFE_METHODS, BasePermission, DjangoModelPermissions
from rest_framework_simplejwt.authentication import AUTH_HEADER_TYPE_BYTES, JWTAuthentication

from .models import Student
from .signals import course_completed, student_passed


def complete_course(student, course=None):
    """Record an explicit completion for the primary course or another enrolled course."""
    if student.pk is None or student._state.adding:
        raise ValueError("Save the student before recording a course completion.")

    name = str(student.course if course is None else course).strip()
    if not name or (name != student.course and not student.courses.filter(name=name).exists()):
        raise ValueError("The student is not enrolled in this course.")

    course_completed.send(sender=Student, student=student, course=name)


def check_result(student, marks):
    if marks >= 35:
        student_passed.send(
            sender=Student,
            student=student,
            marks=marks
        )
        return "PASS"
    return "FAIL"


class BearerAuthentication(JWTAuthentication):
    """Prefer an explicit JWT while keeping the existing session challenge behavior."""

    def authenticate_header(self, request):
        parts = (self.get_header(request) or b"").split()
        if parts and parts[0] in AUTH_HEADER_TYPE_BYTES:
            return super().authenticate_header(request)
        return None


ADMIN = "Admin"
TEACHER = "Teacher"
PRINCIPAL = "Principal"
STUDENT = "Student"

ROSTER_ROLES = (ADMIN, PRINCIPAL, TEACHER)
WRITE_PERMISSIONS = {
    "create": "students.add_student",
    "update": "students.change_student",
    "partial_update": "students.change_student",
    "destroy": "students.delete_student",
}


def student_role(user):
    if not user.is_authenticated or not user.is_active:
        return None
    if user.is_staff or user.is_superuser:
        return ADMIN

    groups = set(user.groups.filter(name__in=(PRINCIPAL, TEACHER, STUDENT)).values_list("name", flat=True))
    for role in (PRINCIPAL, TEACHER, STUDENT):
        if role in groups:
            return role

    # Existing accounts can have a linked profile from before the groups were created.
    if hasattr(user, "student"):
        return STUDENT
    return None


def student_records_for(user, queryset):
    role = student_role(user)
    if role in (ADMIN, PRINCIPAL):
        return queryset
    if role == TEACHER:
        return queryset.filter(assigned_teacher_id=user.pk)
    if role == STUDENT:
        return queryset.filter(user_id=user.pk)
    return queryset.none()


def can_access_students(user, action):
    role = student_role(user)
    if action in ("list", "summary", "metadata"):
        return role in ROSTER_ROLES
    if action in ("retrieve", "result"):
        return role in (*ROSTER_ROLES, STUDENT)
    if action == "partial_update" and role == TEACHER:
        return user.has_perm("students.change_student")
    if role == ADMIN and action in WRITE_PERMISSIONS:
        return user.has_perms(("students.view_student", WRITE_PERMISSIONS[action]))
    return False


class StudentAccess(BasePermission):
    message = "You do not have permission for this action."

    def has_permission(self, request, view):
        return can_access_students(request.user, view.action)

    def has_object_permission(self, request, view, obj):
        user = request.user
        role = student_role(user)
        if role == TEACHER:
            return obj.assigned_teacher_id == user.pk
        if role == STUDENT:
            return obj.user_id == user.pk
        return role in (ADMIN, PRINCIPAL)


class IsOwnStudentProfile(BasePermission):
    message = "You can only read your own student profile."

    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.is_active and request.method in SAFE_METHODS

    def has_object_permission(self, request, view, obj):
        return obj.user_id == request.user.pk


class ViewAndWritePermissions(DjangoModelPermissions):
    """Require view access plus the model permission for each write."""

    def get_required_permissions(self, method, model_cls):
        permissions = super().get_required_permissions(method, model_cls)
        opts = model_cls._meta
        return [f"{opts.app_label}.view_{opts.model_name}", *permissions]


class CanReadTeacherDirectory(BasePermission):
    def has_permission(self, request, view):
        meta = get_user_model()._meta
        return request.user.has_perm(f"{meta.app_label}.view_{meta.model_name}")
