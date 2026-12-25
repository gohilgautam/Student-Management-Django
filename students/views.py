import logging

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import DatabaseError, InterfaceError, connection, transaction
from django.db.models import Avg, Count, Max, Min, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import NoReverseMatch, reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe
from rest_framework import generics, mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import (
    SAFE_METHODS, AllowAny, IsAdminUser, IsAuthenticated, IsAuthenticatedOrReadOnly,
)
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView, TokenVerifyView

from .models import Course, LoginHistory, Student, Teacher
from .serializers import (
    AccountTokenVerifySerializer, ActiveAccountRefreshSerializer, ChangePasswordSerializer,
    CourseSerializer, CourseSummarySerializer, ForgotPasswordSerializer, LoginSerializer,
    LogoutSerializer, PublicCourseSerializer, RegisterSerializer, ResetPasswordSerializer,
    SchoolAccountForm, StudentFilterSerializer, StudentForm, StudentMarksForm,
    StudentMarksSerializer, StudentProfileSerializer, StudentSearchForm, StudentSerializer,
    TeacherDirectorySerializer, TeacherSerializer,
)
from .services import (
    ADMIN, ROSTER_ROLES, STUDENT, TEACHER, CanReadTeacherDirectory, IsOwnStudentProfile,
    StudentAccess, ViewAndWritePermissions, can_access_students, student_records_for, student_role,
)


logger = logging.getLogger(__name__)


@require_safe
@never_cache
def health_check(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except (DatabaseError, InterfaceError) as exc:
        logger.error("Database health check failed (%s)", type(exc).__name__)
        return JsonResponse(
            {"status": "unhealthy", "database": "disconnected"},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    return JsonResponse({"status": "healthy", "database": "connected"})


def student_management_required(action):
    def check_access(user):
        if not can_access_students(user, action):
            raise PermissionDenied
        return True

    return user_passes_test(check_access)


@require_http_methods(["GET", "POST"])
def register_view(request):
    form = UserCreationForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = form.save()
            user.groups.add(Group.objects.get(name=STUDENT))
        return redirect("login")
    return render(request, "students/register.html", {"form": form})


def student_summary(students):
    stats = students.aggregate(
        total=Count("pk"),
        average=Avg("marks"),
        passed=Count("pk", filter=Q(marks__gte=35)),
    )
    if stats["total"]:
        stats["rate"] = round(100 * stats["passed"] / stats["total"], 1)
    return stats


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def dashboard(request):
    user = request.user
    role = student_role(user)
    can_create_accounts = role == ADMIN and user.has_perms(("auth.add_user", "auth.change_user"))
    account_form = None
    if request.method == "POST":
        if not can_create_accounts:
            raise PermissionDenied
        account_form = SchoolAccountForm(request.POST)
        if account_form.is_valid():
            account_role = account_form.cleaned_data["role"]
            with transaction.atomic():
                new_user = account_form.save()
                new_user.groups.add(Group.objects.get(name=account_role))
            messages.success(request, f"{account_role} account created for {new_user.get_username()}.")
            return redirect(reverse("dashboard", query=request.GET))
    elif can_create_accounts:
        account_form = SchoolAccountForm()

    context = {
        "role": role,
        "account_form": account_form,
        "dashboard_roster": True,
    }
    if role in ROSTER_ROLES:
        roster = student_records_for(user, Student.objects.all())
        context.update(student_roster_context(request, roster, role == TEACHER, reverse("dashboard")))
        ranges = [(0, 34), (35, 49), (50, 64), (65, 79), (80, 100)]
        counts = roster.aggregate(**{
            f"{low}-{high}": Count("pk", filter=Q(marks__range=(low, high)))
            for low, high in ranges
        })
        context["distribution"] = counts.items()
    elif role == STUDENT:
        context["student"] = getattr(user, "student", None)
    return render(request, "students/dashboard.html", context)


def student_roster_context(request, roster, teacher_view, roster_url):
    form = StudentSearchForm(request.GET)
    students = roster.order_by("-id")
    if form.is_valid():
        name = form.cleaned_data.get("name")
        minimum = form.cleaned_data.get("min_marks")
        maximum = form.cleaned_data.get("max_marks")
        if name:
            students = students.filter(name__icontains=name)
        if minimum is not None:
            students = students.filter(marks__gte=minimum)
        if maximum is not None:
            students = students.filter(marks__lte=maximum)
    else:
        students = Student.objects.none()

    can_edit_student = can_access_students(request.user, "partial_update")
    return {
        "can_manage_students": True,
        "teacher_view": teacher_view,
        "roster_url": roster_url,
        "can_add_student": can_access_students(request.user, "create"),
        "can_edit_student": can_edit_student and not teacher_view,
        "can_edit_marks": can_edit_student and teacher_view,
        "can_delete_student": can_access_students(request.user, "destroy"),
        "students": Paginator(students, 10).get_page(request.GET.get("page")),
        "stats": student_summary(roster),
        "form": form,
    }


@login_required
@student_management_required("list")
def student_list(request, *, teacher_only=False):
    teacher_view = student_role(request.user) == TEACHER
    if teacher_only and not teacher_view:
        raise PermissionDenied

    roster = student_records_for(request.user, Student.objects.all())
    roster_url = reverse("teacher_gradebook" if teacher_view else "student_list")
    context = student_roster_context(request, roster, teacher_view, roster_url)
    return render(request, "students/student_list.html", context)


def student_return_url(request, default_route="student_list"):
    query = request.GET.copy()
    if query.pop("from_dashboard", []) == ["1"]:
        return reverse("dashboard", query=query)
    return reverse(default_route, query=query if default_route == "teacher_gradebook" else None)


@login_required
@student_management_required("create")
@require_http_methods(["GET", "POST"])
def add_student(request):
    return_url = student_return_url(request)
    if request.method == "POST":
        form = StudentForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Student added successfully.")
            return redirect(return_url)
    else:
        form = StudentForm()

    return render(request, "students/student_form.html", {
        "can_manage_students": True,
        "form": form,
        "return_url": return_url,
        "title": "Add Student",
    })


@login_required
@student_management_required("partial_update")
@require_http_methods(["GET", "POST"])
def update_student(request, pk):
    roster = student_records_for(request.user, Student.objects.all())
    student = get_object_or_404(roster, pk=pk)
    data = request.POST if request.method == "POST" else None
    teacher = student_role(request.user) == TEACHER
    if teacher:
        form = StudentMarksForm(data, initial={"marks": student.marks})
        return_url = student_return_url(request, "teacher_gradebook")
    else:
        form = StudentForm(data, instance=student)
        return_url = student_return_url(request)

    if request.method == "POST" and form.is_valid():
        if teacher:
            if not student.update_assigned_marks(request.user, form.cleaned_data["marks"]):
                raise Http404
            messages.success(request, f"Marks saved for {student.name}.")
        else:
            form.save()
            messages.success(request, "Student updated successfully.")
        return redirect(return_url)

    return render(request, "students/student_form.html", {
        "can_manage_students": True,
        "teacher_view": teacher,
        "form": form,
        "return_url": return_url,
        "title": f"Update marks for {student.name}" if teacher else "Update Student",
    })


@login_required
@student_management_required("destroy")
@require_http_methods(["GET", "POST"])
def delete_student(request, pk):
    return_url = student_return_url(request)
    student = get_object_or_404(Student, pk=pk)
    if request.method == "POST":
        student.delete()
        messages.success(request, "Student deleted successfully.")
        return redirect(return_url)

    return render(request, "students/student_delete.html", {
        "student": student, "can_manage_students": True, "return_url": return_url,
    })


class StudentViewSet(viewsets.ModelViewSet):
    queryset = Student.objects.order_by("id")
    serializer_class = StudentSerializer
    permission_classes = [IsAuthenticated, StudentAccess]
    lookup_value_converter = "int"
    pagination_class = None

    def get_serializer_class(self):
        if self.action == "partial_update" and student_role(self.request.user) == TEACHER:
            return StudentMarksSerializer
        return super().get_serializer_class()

    def get_queryset(self):
        students = student_records_for(self.request.user, super().get_queryset())
        if self.action not in ("list", "summary"):
            return students

        filters = StudentFilterSerializer(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        params = filters.validated_data
        if params.get("name"):
            students = students.filter(name__icontains=params["name"])
        if params.get("course"):
            students = students.filter(course__iexact=params["course"])
        if params.get("search"):
            search = params["search"]
            students = students.filter(Q(name__icontains=search) | Q(email__icontains=search))
        if "min_marks" in params:
            students = students.filter(marks__gte=params["min_marks"])
        if "max_marks" in params:
            students = students.filter(marks__lte=params["max_marks"])
        return students

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        rows = response.data
        response.data = {"count": len(rows), "students": rows}
        return response

    def create(self, request, *args, **kwargs):
        response = super().create(request, *args, **kwargs)
        response.data = {
            "message": "Student created successfully",
            "student": response.data,
        }
        return response

    @action(detail=False, methods=["get"], permission_classes=[IsAuthenticated, IsOwnStudentProfile],
            serializer_class=StudentProfileSerializer)
    def me(self, request, format=None):
        student = get_object_or_404(Student, user=request.user)
        self.check_object_permissions(request, student)
        profile = self.get_serializer({
            "username": request.user.get_username(),
            "student": student,
        })
        return Response(profile.data)

    @action(detail=False, methods=["get"])
    def summary(self, request, format=None):
        students = self.filter_queryset(self.get_queryset())
        return Response(students.aggregate(
            count=Count("pk"),
            average_marks=Avg("marks"),
            highest_marks=Max("marks"),
            lowest_marks=Min("marks"),
        ))

    @action(detail=True, methods=["get"])
    def result(self, request, pk=None, format=None):
        student = self.get_object()
        return Response({
            "name": student.name,
            "marks": student.marks,
            "result": "Pass" if student.marks >= 35 else "Fail",
        })


class TeacherViewSet(viewsets.ModelViewSet):
    queryset = Teacher.objects.order_by("pk")
    serializer_class = TeacherSerializer
    permission_classes = [ViewAndWritePermissions]
    lookup_value_converter = "int"


class CourseViewSet(viewsets.ModelViewSet):
    queryset = Course.objects.order_by("pk")
    serializer_class = CourseSerializer
    permission_classes = [ViewAndWritePermissions]
    lookup_value_converter = "int"


class CourseSummaryViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = CourseSummarySerializer
    permission_classes = [IsAuthenticated, StudentAccess]

    def get_queryset(self):
        return (
            student_records_for(self.request.user, Student.objects.all())
            .exclude(course="")
            .values("course")
            .annotate(student_count=Count("pk"))
            .order_by("course")
        )


class TeacherDirectoryViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = TeacherDirectorySerializer
    permission_classes = [IsAuthenticated, CanReadTeacherDirectory]
    lookup_value_converter = "int"

    def get_queryset(self):
        return get_user_model().objects.filter(is_active=True, groups__name=TEACHER).order_by("pk")


class PublicAPI(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        return Response({"message": "Welcome to the Student Management System"})


class ProfileInfo(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({"username": request.user.get_username(), "email": request.user.email})


class AdminDashboardAPI(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        return Response({"message": "Welcome to the admin dashboard"})


class PublicCourseViewSet(viewsets.ModelViewSet):
    queryset = Course.objects.order_by("pk")
    serializer_class = PublicCourseSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]
    lookup_value_converter = "int"

    def get_permissions(self):
        permissions = super().get_permissions()
        if self.request.method not in SAFE_METHODS:
            permissions.append(ViewAndWritePermissions())
        return permissions


class PublicAuthMixin:
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]


class LoginView(PublicAuthMixin, TokenObtainPairView):
    throttle_scope = "login"
    serializer_class = LoginSerializer


class VerifyView(PublicAuthMixin, TokenVerifyView):
    throttle_scope = "verify"
    serializer_class = AccountTokenVerifySerializer


class RegisterView(PublicAuthMixin, generics.CreateAPIView):
    throttle_scope = "register"
    serializer_class = RegisterSerializer


class RefreshView(PublicAuthMixin, TokenRefreshView):
    throttle_scope = "refresh"
    serializer_class = ActiveAccountRefreshSerializer


class AuthenticatedJWTView(generics.GenericAPIView):
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]


class LogoutView(AuthenticatedJWTView):
    throttle_scope = "logout"
    serializer_class = LogoutSerializer

    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.validated_data["refresh"].blacklist()
        LoginHistory.record(request.user, "LOGOUT", "JWT")
        return Response(status=status.HTTP_204_NO_CONTENT)


class PasswordActionMixin:
    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({"detail": self.success_message})


class ChangePasswordView(PasswordActionMixin, AuthenticatedJWTView):
    throttle_scope = "change-password"
    serializer_class = ChangePasswordSerializer
    success_message = "Password changed successfully."


class ForgotPasswordView(PasswordActionMixin, PublicAuthMixin, generics.GenericAPIView):
    throttle_scope = "forgot-password"
    serializer_class = ForgotPasswordSerializer
    success_message = "If the email exists, a password reset link has been sent."


class ResetPasswordView(PasswordActionMixin, PublicAuthMixin, generics.GenericAPIView):
    throttle_scope = "reset-password"
    serializer_class = ResetPasswordSerializer
    success_message = "Password reset successfully."

    def get(self, request):
        try:
            return redirect(
                "jwt:reset-confirm",
                uidb64=request.query_params.get("uid", ""),
                token=request.query_params.get("token", ""),
            )
        except NoReverseMatch:
            return Response({"detail": "Invalid password reset link."}, status=status.HTTP_400_BAD_REQUEST)
