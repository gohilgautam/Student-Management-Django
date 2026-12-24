"""Topic 13: three resources served by the same DRF router."""
from django.contrib.auth import get_user_model
from django.db.models import Count
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response

from .models import Student
from .serializers import StudentProfileSerializer
from .student_viewsets import StudentAccess, StudentViewSet as BaseStudentViewSet


class StudentViewSet(BaseStudentViewSet):
    """Reuse Topic 12 CRUD, filters, response formats and access rules."""

    # DefaultRouter can pass format="json" for .json URLs. The Topic 12
    # methods take only request, so the wrappers accept the extra keyword.
    @action(
        detail=False, methods=["get"], permission_classes=[IsAuthenticated],
        serializer_class=StudentProfileSerializer,
    )
    def me(self, request, **kwargs):
        return super().me(request)

    @action(detail=False, methods=["get"])
    def summary(self, request, **kwargs):
        return super().summary(request)

    # The method name, URL segment and reverse() name can be different.
    @action(detail=True, methods=["get"], url_path="exam-result", url_name="result")
    def exam_result(self, request, pk=None, **kwargs):
        # get_object() respects the queryset, lookup and object permissions.
        data = self.get_serializer(self.get_object()).data
        # The existing serializer computes Pass/Fail. Reuse its rule.
        return Response({key: data[key] for key in ("id", "marks", "result")})


class CourseSerializer(serializers.Serializer):
    course = serializers.CharField(read_only=True)
    student_count = serializers.IntegerField(read_only=True)


class CourseViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """GET a course summary. No individual Course model exists yet."""

    serializer_class = CourseSerializer
    permission_classes = [IsAuthenticated, StudentAccess]
    pagination_class = None

    def get_queryset(self):
        # One row per course value, ignoring empty strings. No new table.
        return (
            Student.objects.exclude(course="")
            .values("course")
            .annotate(student_count=Count("pk"))
            .order_by("course")
        )


User = get_user_model()


class CanReadTeacherDirectory(BasePermission):
    """The standard Django user model uses the auth.view_user permission."""

    def has_permission(self, request, view):
        meta = User._meta
        return request.user.has_perm(f"{meta.app_label}.view_{meta.model_name}")


class TeacherSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        # Do not publish email, passwords, groups, or administrative flags.
        fields = ("id", "first_name", "last_name")


class TeacherViewSet(viewsets.ReadOnlyModelViewSet):
    """Read active members of the Teacher group using list and detail routes."""

    serializer_class = TeacherSerializer
    permission_classes = [IsAuthenticated, CanReadTeacherDirectory]
    lookup_value_converter = "int"
    pagination_class = None

    def get_queryset(self):
        return User.objects.filter(is_active=True, groups__name="Teacher").order_by("pk")
