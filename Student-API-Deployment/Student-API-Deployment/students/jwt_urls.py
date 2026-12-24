"""Mount under api/v1/auth/ in student_management/urls.py."""
from django.urls import path
from rest_framework_simplejwt.views import TokenObtainPairView, TokenVerifyView

from .jwt_views import LogoutView, RefreshView, RegisterView

app_name = "student_auth"

urlpatterns = [
    path("register/", RegisterView.as_view(), name="register"),
    path("login/", TokenObtainPairView.as_view(), name="login"),
    path("refresh/", RefreshView.as_view(), name="refresh"),
    path("verify/", TokenVerifyView.as_view(), name="verify"),
    path("logout/", LogoutView.as_view(), name="logout"),
]
