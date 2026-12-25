from django.contrib.auth.views import LoginView, LogoutView, PasswordResetConfirmView
from django.urls import include, path, reverse_lazy
from django.views.generic import RedirectView
from rest_framework.permissions import AllowAny
from rest_framework.routers import APIRootView, DefaultRouter, SimpleRouter

from . import views


# Keep both forms of the unversioned API URLs.
router = DefaultRouter(use_regex_path=False)
slashless_router = SimpleRouter(use_regex_path=False, trailing_slash=False)
for basename, viewset in [
    ("student", views.StudentViewSet),
    ("teacher", views.TeacherViewSet),
    ("course", views.CourseViewSet),
]:
    router.register(f"{basename}s", viewset, basename=basename)
    slashless_router.register(f"{basename}s", viewset, basename=f"{basename}-no-slash")


class VersionedAPIRootView(APIRootView):
    permission_classes = [AllowAny]


class VersionedRouter(DefaultRouter):
    APIRootView = VersionedAPIRootView


school_router = VersionedRouter(use_regex_path=False)
school_router.register("students", views.StudentViewSet, basename="student")
school_router.register("courses", views.CourseSummaryViewSet, basename="course")
school_router.register("teachers", views.TeacherDirectoryViewSet, basename="teacher")

permission_router = SimpleRouter(use_regex_path=False)
permission_router.register("courses", views.PublicCourseViewSet, basename="public-course")
permission_patterns = [
    path("public/", views.PublicAPI.as_view(), name="public"),
    path("profile/", views.ProfileInfo.as_view(), name="profile"),
    path("admin/", views.AdminDashboardAPI.as_view(), name="admin"),
    *permission_router.urls,
]

jwt_patterns = [
    path("login/", views.LoginView.as_view(), name="login"),
    path("verify/", views.VerifyView.as_view(), name="verify"),
    path("refresh/", views.RefreshView.as_view(), name="refresh"),
    path("logout/", views.LogoutView.as_view(), name="logout"),
    path("change-password/", views.ChangePasswordView.as_view(), name="change-password"),
    path("forgot-password/", views.ForgotPasswordView.as_view(), name="forgot-password"),
    path("reset-password/", views.ResetPasswordView.as_view(), name="reset-password"),
    path(
        "reset-password/<slug:uidb64>/<slug:token>/",
        PasswordResetConfirmView.as_view(
            template_name="students/password_reset_confirm.html",
            success_url=reverse_lazy("login"),
        ),
        name="reset-confirm",
    ),
    path("register/", views.RegisterView.as_view(), name="register"),
]

student_list = views.StudentViewSet.as_view({"get": "list", "post": "create"})
student_detail = views.StudentViewSet.as_view({
    "get": "retrieve",
    "put": "update",
    "patch": "partial_update",
    "delete": "destroy",
})

urlpatterns = [
    path("api/health/", views.health_check, name="health_check"),
    path("api/", include(router.urls + slashless_router.urls)),
    path("api/v1/", include((school_router.urls, "school"))),
    path("api/v1/permissions/", include((permission_patterns, "permissions"))),
    path("api/v1/auth/", include((jwt_patterns, "jwt"))),
    path("", RedirectView.as_view(pattern_name="dashboard")),
    path("register/", views.register_view, name="register"),
    path("login/", LoginView.as_view(template_name="students/login.html"), name="login"),
    path("logout/", LogoutView.as_view(next_page="login"), name="logout"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("teachers/gradebook/", views.student_list, {"teacher_only": True}, name="teacher_gradebook"),
    path("students/", views.student_list, name="student_list"),
    path("students/add/", views.add_student, name="add_student"),
    path("students/update/<int:pk>/", views.update_student, name="update_student"),
    path("students/delete/<int:pk>/", views.delete_student, name="delete_student"),
    path("student/", student_list, name="student_viewset_list"),
    path("students/<int:pk>/", student_detail, name="student_viewset_detail"),
]
