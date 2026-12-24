"""Function-based DRF views for the student_management project."""
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from .models import Student
from .serializers import (
    StudentFilterSerializer,
    StudentProfileSerializer,
    StudentSerializer,
)


def check_student_permissions(request):
    """The management endpoints require view access plus any write permission."""
    required = ["students.view_student"]
    write_permission = {
        "POST": "students.add_student",
        "PUT": "students.change_student",
        "PATCH": "students.change_student",
        "DELETE": "students.delete_student",
    }.get(request.method)
    if write_permission:
        required.append(write_permission)
    if not request.user.has_perms(required):
        raise PermissionDenied("You do not have permission for this action.")


@api_view(["GET"])
@permission_classes([AllowAny])
def home_api(request):
    return Response({
        "message": "Student Management REST API",
        "success": True,
        "endpoints": {
            "students": "/api/students/",
            "student_detail": "/api/students/1/",
            "my_profile": "/api/students/me/",
        },
    })


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def students_api(request):
    check_student_permissions(request)

    if request.method == "POST":
        # No existing instance means save() will create a row.
        serializer = StudentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({
            "message": "Student created successfully",
            "student": serializer.data,
        }, status=status.HTTP_201_CREATED)

    # GET can include optional filters, e.g. ?course=Python&min_marks=75
    filters = StudentFilterSerializer(data=request.query_params)
    filters.is_valid(raise_exception=True)
    params = filters.validated_data
    students = Student.objects.order_by("id")

    if params.get("name"):
        students = students.filter(name__icontains=params["name"])
    if params.get("course"):
        students = students.filter(course__iexact=params["course"])
    if "min_marks" in params:
        students = students.filter(marks__gte=params["min_marks"])
    if "max_marks" in params:
        students = students.filter(marks__lte=params["max_marks"])

    # many=True produces a list of student representations.
    data = StudentSerializer(students, many=True).data
    return Response({"count": len(data), "students": data})


@api_view(["GET", "PUT", "PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
def student_detail_api(request, pk):
    # Check access before looking up the student ID.
    check_student_permissions(request)
    student = get_object_or_404(Student, pk=pk)

    if request.method == "GET":
        return Response(StudentSerializer(student).data)

    if request.method == "DELETE":
        student.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    # An existing instance means save() will update this row.
    # PUT expects all required fields. PATCH accepts only the fields to change.
    serializer = StudentSerializer(
        instance=student,
        data=request.data,
        partial=request.method == "PATCH",
    )
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_profile_api(request):
    # Only the signed-in account can select its own linked student record here.
    student = get_object_or_404(Student, user=request.user)
    profile = StudentProfileSerializer({
        "username": request.user.get_username(),
        "student": student,
    })
    return Response(profile.data)
