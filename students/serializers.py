from binascii import Error as BinasciiError
from collections.abc import Mapping

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import PasswordResetForm, UserCreationForm
from django.contrib.auth.models import Group
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.validators import UniqueValidator
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer, TokenRefreshSerializer
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import RefreshToken, UntypedToken

from .models import Course, LoginHistory, Student, Teacher
from .services import PRINCIPAL, STUDENT, TEACHER

User = get_user_model()


class StudentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Student
        fields = [
            "id",
            "registration_code",
            "name",
            "age",
            "email",
            "course",
            "marks"
        ]
        read_only_fields = ["id", "registration_code"]
        extra_kwargs = {
            "email": {"validators": [UniqueValidator(queryset=Student.objects.all(), lookup="iexact")]},
        }


    def validate_name(self, value):
        value = value.strip()
        if len(value) < 3:
            raise serializers.ValidationError(
                "Name must contain at least 3 characters."
            )
        return value

    def validate_age(self, value):
        if value < 18 or value > 60:
            raise serializers.ValidationError(
                "Age must be between 18 and 60."
            )
        return value

    def validate_course(self, value):
        allowed_courses = [
            "Python",
            "Django",
            "FastAPI",
            "React",
            "Advanced Python"
        ]
        if value not in allowed_courses:
            raise serializers.ValidationError(
                "Invalid course selected."
            )
        return value

    def validate(self, attrs):
        age = attrs.get(
            "age",
            getattr(self.instance, "age", None)
        )
        course = attrs.get(
            "course",
            getattr(self.instance, "course", None)
        )
        if course == "Advanced Python" and age is not None:
            if age < 21:
                raise serializers.ValidationError({
                    "age": "Advanced Python requires age 21 or above."
                })
        return attrs


class StudentMarksSerializer(serializers.ModelSerializer):
    marks = serializers.IntegerField(min_value=0, max_value=100)
    class Meta:
        model = Student
        fields = ("marks",)

    def to_internal_value(self, data):
        if isinstance(data, Mapping):
            restricted = sorted(set(data) - {"marks", "csrfmiddlewaretoken"})
            if restricted:
                raise serializers.ValidationError({field: "Only marks can be updated." for field in restricted})
        return super().to_internal_value(data)

    def update(self, instance, validated_data):
        if "marks" in validated_data:
            if not instance.update_assigned_marks(self.context["request"].user, validated_data["marks"]):
                raise NotFound()
        return instance


class StudentProfileSerializer(serializers.Serializer):
    username = serializers.CharField(read_only=True)
    student = StudentSerializer(read_only=True)


class StudentFilterSerializer(serializers.Serializer):
    name = serializers.CharField(required=False, allow_blank=True)
    course = serializers.CharField(required=False, allow_blank=True)
    search = serializers.CharField(required=False, allow_blank=True)
    min_marks = serializers.IntegerField(required=False, min_value=0, max_value=100)
    max_marks = serializers.IntegerField(required=False, min_value=0, max_value=100)

    def validate(self, attrs):
        if attrs.get("min_marks", 0) > attrs.get("max_marks", 100):
            raise serializers.ValidationError("Minimum marks cannot exceed maximum marks.")
        return attrs


class TeacherSerializer(serializers.ModelSerializer):
    class Meta:
        model = Teacher
        fields = ["id", "name", "email"]


class CourseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Course
        fields = ["id", "name", "teacher"]


class PublicCourseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Course
        fields = ("id", "name")


class CourseSummarySerializer(serializers.Serializer):
    course = serializers.CharField(read_only=True)
    student_count = serializers.IntegerField(read_only=True)


class TeacherDirectorySerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "first_name", "last_name"]


# Account registration, JWT and password management
class RegisterSerializer(serializers.ModelSerializer):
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

        candidate = User(username=attrs["username"], email=attrs["email"])
        try:
            validate_password(attrs["password"], user=candidate)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": exc.messages}) from exc
        return attrs

    def create(self, validated_data):
        try:
            with transaction.atomic():
                account = User.objects.create_user(**validated_data)
                account.groups.add(Group.objects.get(name=STUDENT))
                return account
        except IntegrityError as exc:
            username = User.normalize_username(validated_data["username"])
            if not User.objects.filter(username=username).exists():
                raise
            raise serializers.ValidationError({
                "username": "An account with these details already exists.",
            }) from exc


class LoginSerializer(TokenObtainPairSerializer):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password"].trim_whitespace = False

    def validate(self, attrs):
        tokens = super().validate(attrs)
        # JWT token issuance does not start a Django session.
        LoginHistory.record(self.user, "LOGIN", "JWT")
        return tokens


class AccountTokenVerifySerializer(serializers.Serializer):
    token = serializers.CharField(write_only=True)

    def validate(self, attrs):
        token = UntypedToken(attrs["token"])
        JWTAuthentication().get_user(token)
        if BlacklistedToken.objects.filter(token__jti=token[api_settings.JTI_CLAIM]).exists():
            raise InvalidToken("Token is blacklisted.")
        return {}


class SingleUseRefreshToken(RefreshToken):
    def verify(self):
        super().verify()
        # Apply the same password-change and account checks as a Bearer request.
        JWTAuthentication().get_user(self)

    def blacklist(self):
        # Two requests can both validate before either one rotates this token.
        entry, created = super().blacklist()
        if not created:
            raise InvalidToken("Refresh token already used.")
        return entry, created


class ActiveAccountRefreshSerializer(TokenRefreshSerializer):
    token_class = SingleUseRefreshToken

    @transaction.atomic
    def validate(self, attrs):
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
            raise serializers.ValidationError("Invalid refresh token.") from exc

        user = self.context["request"].user
        owner = getattr(user, api_settings.USER_ID_FIELD)
        if str(token.get(api_settings.USER_ID_CLAIM)) != str(owner):
            raise serializers.ValidationError("Invalid refresh token.")
        return token


class NewPasswordSerializer(serializers.Serializer):
    new_password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=256)
    new_password_confirm = serializers.CharField(write_only=True, trim_whitespace=False, max_length=256)

    def validate_new_password_for_user(self, attrs, user):
        if attrs["new_password"] != attrs["new_password_confirm"]:
            raise serializers.ValidationError({"new_password_confirm": "Passwords do not match."})
        try:
            validate_password(attrs["new_password"], user=user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"new_password": exc.messages}) from exc
        attrs["user"] = user
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        account = validated_data["user"]
        user = User.objects.select_for_update().filter(pk=account.pk, is_active=True).first()
        if user is None or user.password != account.password:
            raise serializers.ValidationError("Account changed. Please try again.")
        user.set_password(validated_data["new_password"])
        user.save(update_fields=["password"])
        return user


class ChangePasswordSerializer(NewPasswordSerializer):
    current_password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate(self, attrs):
        user = self.context["request"].user
        if not user.check_password(attrs["current_password"]):
            raise serializers.ValidationError({"current_password": "Current password is incorrect."})
        return self.validate_new_password_for_user(attrs, user)


class ForgotPasswordSerializer(serializers.Serializer):
    email = serializers.EmailField()

    def validate(self, attrs):
        form = PasswordResetForm({"email": attrs["email"]})
        if not form.is_valid():
            raise serializers.ValidationError({"email": "Enter a valid email address."})
        attrs["form"] = form
        return attrs

    def create(self, validated_data):
        request = self.context["request"]
        validated_data["form"].save(
            request=request,
            use_https=request.is_secure(),
            subject_template_name="registration/password_reset_subject.txt",
            email_template_name="registration/password_reset_email_api.txt",
        )
        return {"email": validated_data["email"]}


class ResetPasswordSerializer(NewPasswordSerializer):
    uid = serializers.CharField(max_length=128)
    token = serializers.CharField(max_length=256, write_only=True)

    def validate(self, attrs):
        try:
            uid = force_str(urlsafe_base64_decode(attrs["uid"]))
            user = User.objects.get(pk=uid, is_active=True)
        except (BinasciiError, TypeError, ValueError, OverflowError, User.DoesNotExist) as exc:
            raise serializers.ValidationError({"uid": "Invalid password reset token."}) from exc

        if not default_token_generator.check_token(user, attrs["token"]):
            raise serializers.ValidationError({"token": "Invalid or expired password reset token."})
        return self.validate_new_password_for_user(attrs, user)


# Forms for the student and account pages
class SchoolAccountForm(UserCreationForm):
    role = forms.ChoiceField(choices=[("", "Select a role"), (TEACHER, TEACHER), (PRINCIPAL, PRINCIPAL)])
    field_order = ("role", "username", "password1", "password2")


class StudentForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.is_bound:
            for name in ("user", "assigned_teacher"):
                if self.add_prefix(name) not in self.data:
                    self.fields.pop(name)
        if "user" in self.fields:
            accounts = User.objects
            available = accounts.filter(
                is_active=True, is_staff=False, is_superuser=False, groups__name=STUDENT, student__isnull=True,
            ).exclude(groups__name__in=(TEACHER, PRINCIPAL))
            if self.instance.user_id:
                available |= accounts.filter(pk=self.instance.user_id)
            self.fields["user"].queryset = available.order_by(User.USERNAME_FIELD).distinct()

    age = forms.IntegerField(min_value=1, error_messages={"min_value": "Age must be positive."})
    marks = forms.IntegerField(
        min_value=0,
        max_value=100,
        error_messages={
            "required": "Please enter marks.",
            "min_value": "Marks cannot be negative.",
            "max_value": "Marks cannot exceed 100.",
        },
    )

    class Meta:
        model = Student
        fields = ["name", "email", "age", "course", "marks", "assigned_teacher", "user"]
        labels = {
            "name": "Student Full Name",
            "email": "Email Address",
            "course": "Course Name",
            "user": "Student login",
        }
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "Enter student name"}),
            "email": forms.EmailInput(attrs={"placeholder": "Enter email address"}),
            "course": forms.TextInput(attrs={"placeholder": "Enter course name"}),
        }
        error_messages = {"email": {"unique": "This email already exists."}}

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if len(name) < 2:
            raise forms.ValidationError("Name must contain at least 2 characters.")
        return name


class StudentMarksForm(forms.Form):
    marks = forms.IntegerField(min_value=0, max_value=100)


class StudentSearchForm(forms.Form):
    name = forms.CharField(max_length=100, required=False, label="Search student")
    min_marks = forms.IntegerField(min_value=0, max_value=100, required=False)
    max_marks = forms.IntegerField(min_value=0, max_value=100, required=False)

    def clean(self):
        cleaned_data = super().clean()
        minimum = cleaned_data.get("min_marks")
        maximum = cleaned_data.get("max_marks")
        if minimum is not None and maximum is not None and minimum > maximum:
            raise forms.ValidationError("Minimum marks cannot exceed maximum marks.")
        return cleaned_data
