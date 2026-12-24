"""Topic 15: registration, refresh and logout for Django's username-based User."""
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from rest_framework import serializers
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import RefreshToken

User = get_user_model()


class RegisterSerializer(serializers.ModelSerializer):
    # Never return either password field in a response.
    password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=256)
    password_confirm = serializers.CharField(write_only=True, trim_whitespace=False, max_length=256)

    class Meta:
        model = User
        fields = ("id", "username", "email", "password", "password_confirm")
        read_only_fields = ("id",)
        extra_kwargs = {"email": {"required": True, "allow_blank": False}}

    def validate(self, attrs):
        if attrs["password"] != attrs.pop("password_confirm"):
            raise serializers.ValidationError({"password_confirm": "Passwords do not match."})

        # Apply the validators in settings.AUTH_PASSWORD_VALIDATORS.
        candidate = User(username=attrs["username"], email=attrs["email"])
        try:
            validate_password(attrs["password"], user=candidate)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": exc.messages}) from exc
        return attrs

    def create(self, validated_data):
        # Only accept account fields. Never assign groups, staff flags or Student IDs.
        try:
            with transaction.atomic():
                return User.objects.create_user(
                    username=validated_data["username"],
                    email=validated_data["email"],
                    password=validated_data["password"],
                )
        except IntegrityError as exc:
            raise serializers.ValidationError(
                {"username": "An account with these details already exists."}
            ) from exc


class ActiveAccountRefreshSerializer(TokenRefreshSerializer):
    def validate(self, attrs):
        # Simple JWT handles signature, expiry, rotation and the blacklist.
        try:
            return super().validate(attrs)
        except User.DoesNotExist as exc:
            raise InvalidToken("This account is no longer available.") from exc


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField(write_only=True)

    def validate_refresh(self, value):
        try:
            token = RefreshToken(value)
        except TokenError as exc:
            raise serializers.ValidationError("Invalid or expired refresh token.") from exc

        # The bearer access token and the submitted refresh must belong to one user.
        account = self.context["request"].user
        account_id = getattr(account, api_settings.USER_ID_FIELD)
        if str(token.get(api_settings.USER_ID_CLAIM)) != str(account_id):
            raise serializers.ValidationError("Refresh token belongs to another account.")
        return token
