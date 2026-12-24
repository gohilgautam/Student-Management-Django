"""Topic 15: JSON endpoints for user registration and JWT sessions."""
from rest_framework import generics, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.views import TokenRefreshView

from .jwt_serializers import (
    ActiveAccountRefreshSerializer,
    LogoutSerializer,
    RegisterSerializer,
)


class RegisterView(generics.CreateAPIView):
    # A new user has no credentials yet.
    authentication_classes = []
    permission_classes = [AllowAny]
    serializer_class = RegisterSerializer


class RefreshView(TokenRefreshView):
    serializer_class = ActiveAccountRefreshSerializer


class LogoutView(generics.GenericAPIView):
    # A browser session or Basic Auth alone cannot authorize JWT logout.
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsAuthenticated]
    serializer_class = LogoutSerializer

    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.validated_data["refresh"].blacklist()
        # Existing access tokens expire normally. Discard both tokens on the client.
        return Response(status=status.HTTP_204_NO_CONTENT)
