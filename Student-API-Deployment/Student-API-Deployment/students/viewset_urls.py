"""Topic 12 routes. Mount with path("api/", include("students.viewset_urls"))."""
from django.urls import path
from rest_framework.routers import SimpleRouter

from .api_views import home_api
from .student_viewsets import StudentViewSet

# Integer primary keys keep the original /students/<int:pk>/ URL behavior.
router = SimpleRouter(use_regex_path=False)
router.register("students", StudentViewSet, basename="student")

# Retain the Django reverse() names used by Topic 11 tests and templates.
# This changes names only. The router still binds the actions and their permissions.
legacy_names = {
    "student-list": "students_api",
    "student-detail": "student_detail_api",
    "student-me": "my_profile_api",
}
for route in router.urls:
    route.name = legacy_names.get(route.name, route.name)

urlpatterns = [
    path("", home_api, name="home_api"),
    *router.urls,
]
