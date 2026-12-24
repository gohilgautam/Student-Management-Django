"""Topic 14: view-level model permissions and object-level profile ownership."""
from rest_framework.exceptions import MethodNotAllowed
from rest_framework.permissions import (
    BasePermission, DjangoModelPermissions, SAFE_METHODS,
)


class StudentManagementPermission(DjangoModelPermissions):
    """Require view_student for every management operation, including writes."""

    message = "You do not have permission for this action."

    def has_permission(self, request, view):
        user = request.user
        # Check read access before running any user-supplied filters.
        if not user.is_authenticated or not user.is_active:
            return False
        if not user.has_perm("students.view_student"):
            return False

        # A read-only route such as exam-result never accepts POST.
        # Report 405 before trying to check an unrelated add permission.
        if request.method not in view.allowed_methods:
            raise MethodNotAllowed(request.method)

        # DRF checks add_student for POST, change_student for PUT/PATCH,
        # and delete_student for DELETE, using the view's queryset model.
        return super().has_permission(request, view)


class IsOwnStudentProfile(BasePermission):
    """An active account may read only the profile linked to that account."""

    message = "You can only read your own student profile."

    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.is_active
            and request.method in SAFE_METHODS
        )

    def has_object_permission(self, request, view, obj):
        return (
            self.has_permission(request, view)
            and obj.user_id == request.user.pk
        )
