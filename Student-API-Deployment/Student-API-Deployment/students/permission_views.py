"""Topic 14. Keep the existing v1 routes, serializers and response formats."""
from django.shortcuts import get_object_or_404
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Student
from .permissions import IsOwnStudentProfile, StudentManagementPermission
from .router_views import StudentViewSet as RoutedStudentViewSet
from .serializers import StudentProfileSerializer


class StudentViewSet(RoutedStudentViewSet):
    # These checks also cover the inherited summary and exam-result actions.
    permission_classes = [IsAuthenticated, StudentManagementPermission]

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[IsAuthenticated, IsOwnStudentProfile],
        serializer_class=StudentProfileSerializer,
    )
    def me(self, request, **kwargs):
        # An account with no linked student gets 404. Ignore client-provided IDs.
        student = get_object_or_404(Student, user=request.user)

        # A direct ORM lookup does not automatically call has_object_permission.
        self.check_object_permissions(request, student)

        profile = self.get_serializer({
            "username": request.user.get_username(),
            "student": student,
        })
        return Response(profile.data)
