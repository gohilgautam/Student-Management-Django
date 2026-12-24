"""Topic 14: use this URL module in place of students.router_urls for /api/v1/."""
from rest_framework.routers import DefaultRouter

from .permission_views import StudentViewSet
from .router_views import CourseViewSet, TeacherViewSet

# Retain the existing reverse() names and all three URL prefixes.
app_name = "school"
router = DefaultRouter(use_regex_path=False)
router.register("students", StudentViewSet, basename="student")
router.register("courses", CourseViewSet, basename="course")
router.register("teachers", TeacherViewSet, basename="teacher")
urlpatterns = router.urls
