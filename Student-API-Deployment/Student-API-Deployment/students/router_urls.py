"""Add path("api/v1/", include("students.router_urls")) to the project URLs."""
from rest_framework.routers import DefaultRouter

from .router_views import CourseViewSet, StudentViewSet, TeacherViewSet

# Use this namespace in reverse(), e.g. reverse("school:student-list").
app_name = "school"

# Use Django path() converters such as <int:pk> for student/teacher IDs.
router = DefaultRouter(use_regex_path=False)

# The prefix is the URL segment. The basename produces reverse() names.
router.register("students", StudentViewSet, basename="student")
router.register("courses", CourseViewSet, basename="course")
router.register("teachers", TeacherViewSet, basename="teacher")

# DefaultRouter also provides the API root and optional format suffixes.
urlpatterns = router.urls
