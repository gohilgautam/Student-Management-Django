"""Add path("api/generic/", include("students.generic_urls")) to the project URLs."""
from django.urls import path
from .generic_views import (
    MyProfileView,
    StudentDetailView,
    StudentListCreateView,
    StudentSummaryView,
)

# Keep the URL names separate from the existing ViewSet URLs.
app_name = "generic_students"
urlpatterns = [
    path("students/", StudentListCreateView.as_view(), name="students_api"),
    path("students/me/", MyProfileView.as_view(), name="my_profile_api"),
    path("students/summary/", StudentSummaryView.as_view(), name="student-summary"),
    path("students/<int:pk>/", StudentDetailView.as_view(), name="student_detail_api"),
]
