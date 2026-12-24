"""Topic 12: one DRF ModelViewSet for student records and reports."""
from django.db.models import Avg, Count, Max, Min
from django.shortcuts import get_object_or_404
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response

from .models import Student
from .serializers import (
    StudentFilterSerializer,
    StudentProfileSerializer,
    StudentSerializer,
)


class StudentAccess(BasePermission):
    """Protect management actions with the same permissions as Topic 11."""

    message = "You do not have permission for this action."
    write_permissions = {
        "create": "students.add_student",
        "update": "students.change_student",
        "partial_update": "students.change_student",
        "destroy": "students.delete_student",
    }

    def has_permission(self, request, view):
        required = ["students.view_student"]
        extra = self.write_permissions.get(view.action)
        if extra:
            required.append(extra)
        return request.user.has_perms(required)


class StudentViewSet(viewsets.ModelViewSet):
    """DRF supplies retrieve, update, partial_update and destroy automatically."""

    queryset = Student.objects.order_by("id")
    serializer_class = StudentSerializer
    permission_classes = [IsAuthenticated, StudentAccess]
    lookup_value_converter = "int"
    # Keep Topic 11's unpaginated list and custom response format.
    pagination_class = None

    def get_queryset(self):
        """Share the search filters between the student list and the summary."""
        students = super().get_queryset()
        if self.action not in ("list", "summary"):
            return students

        filters = StudentFilterSerializer(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        params = filters.validated_data
        if params.get("name"):
            students = students.filter(name__icontains=params["name"])
        if params.get("course"):
            students = students.filter(course__iexact=params["course"])
        # A score of zero is a valid filter, so check whether the key exists.
        if "min_marks" in params:
            students = students.filter(marks__gte=params["min_marks"])
        if "max_marks" in params:
            students = students.filter(marks__lte=params["max_marks"])
        return students

    def list(self, request, *args, **kwargs):
        """Keep the count and students keys used by the previous API."""
        response = super().list(request, *args, **kwargs)
        rows = response.data
        response.data = {"count": len(rows), "students": rows}
        return response

    def create(self, request, *args, **kwargs):
        """Let DRF validate and save, then keep the original success message."""
        response = super().create(request, *args, **kwargs)
        response.data = {
            "message": "Student created successfully",
            "student": response.data,
        }
        return response

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[IsAuthenticated],
        serializer_class=StudentProfileSerializer,
    )
    def me(self, request):
        """GET /api/students/me/ uses the login account as the only lookup."""
        student = get_object_or_404(Student, user=request.user)
        profile = self.get_serializer({
            "username": request.user.get_username(),
            "student": student,
        })
        return Response(profile.data)

    @action(detail=False, methods=["get"])
    def summary(self, request):
        """GET /api/students/summary/ requires the view_student permission."""
        students = self.filter_queryset(self.get_queryset())
        # One aggregate query. An empty selection yields count 0 and null scores.
        totals = students.aggregate(
            count=Count("pk"),
            average_marks=Avg("marks"),
            highest_marks=Max("marks"),
            lowest_marks=Min("marks"),
        )
        return Response(totals)
