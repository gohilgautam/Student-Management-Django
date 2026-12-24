"""DRF generic views for the Student Management System."""
from django.db.models import Avg, Count, Max, Min
from django.shortcuts import get_object_or_404
from rest_framework import generics
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response

from .models import Student
from .serializers import (
    StudentFilterSerializer,
    StudentProfileSerializer,
    StudentSerializer,
)


class StudentManagementAccess(BasePermission):
    """All management operations need view permission, plus any write permission."""

    message = "You do not have permission for this action."
    write_permissions = {
        "POST": "students.add_student",
        "PUT": "students.change_student",
        "PATCH": "students.change_student",
        "DELETE": "students.delete_student",
    }

    def has_permission(self, request, view):
        # Generic views dispatch HTTP methods directly. They do not set view.action.
        required = ["students.view_student"]
        extra = self.write_permissions.get(request.method)
        if extra:
            required.append(extra)
        return request.user.has_perms(required)


class StudentFiltersMixin:
    """Use the same validated GET parameters in the list and summary views."""

    def get_queryset(self):
        students = super().get_queryset()
        filters = StudentFilterSerializer(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        params = filters.validated_data

        if params.get("name"):
            students = students.filter(name__icontains=params["name"])
        if params.get("course"):
            students = students.filter(course__iexact=params["course"])
        # Zero is a valid score, so test whether each key exists.
        if "min_marks" in params:
            students = students.filter(marks__gte=params["min_marks"])
        if "max_marks" in params:
            students = students.filter(marks__lte=params["max_marks"])
        return students


class StudentListCreateView(StudentFiltersMixin, generics.ListCreateAPIView):
    """GET a filtered list or POST a new student."""

    queryset = Student.objects.order_by("id")
    serializer_class = StudentSerializer
    permission_classes = [IsAuthenticated, StudentManagementAccess]
    pagination_class = None  # Keep the same response format as the ViewSet.

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        rows = response.data
        response.data = {"count": len(rows), "students": rows}
        return response

    def create(self, request, *args, **kwargs):
        # DRF validates, calls perform_create(), and returns HTTP 201.
        response = super().create(request, *args, **kwargs)
        response.data = {
            "message": "Student created successfully",
            "student": response.data,
        }
        return response


class StudentDetailView(generics.RetrieveUpdateDestroyAPIView):
    """GET, PUT, PATCH and DELETE a student using <int:pk> in the URL."""

    queryset = Student.objects.all()
    serializer_class = StudentSerializer
    permission_classes = [IsAuthenticated, StudentManagementAccess]


class MyProfileView(generics.GenericAPIView):
    """GET the profile linked to the signed-in account."""

    serializer_class = StudentProfileSerializer
    permission_classes = [IsAuthenticated]

    def get(self, request):
        # Never accept a student ID or account ID from the client here.
        student = get_object_or_404(Student, user=request.user)
        profile = self.get_serializer({
            "username": request.user.get_username(),
            "student": student,
        })
        return Response(profile.data)


class StudentSummaryView(StudentFiltersMixin, generics.GenericAPIView):
    """GET aggregate marks for the filtered group of students."""

    queryset = Student.objects.all()
    serializer_class = StudentFilterSerializer
    permission_classes = [IsAuthenticated, StudentManagementAccess]

    def get(self, request):
        students = self.filter_queryset(self.get_queryset())
        summary = students.aggregate(
            count=Count("pk"),
            average_marks=Avg("marks"),
            highest_marks=Max("marks"),
            lowest_marks=Min("marks"),
        )
        return Response(summary)
