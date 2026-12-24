from django.urls import path
from . import api_views

urlpatterns = [
    path("", api_views.home_api, name="home_api"),
    path("students/", api_views.students_api, name="students_api"),
    path("students/me/", api_views.my_profile_api, name="my_profile_api"),
    path("students/<int:pk>/", api_views.student_detail_api, name="student_detail_api"),
]
