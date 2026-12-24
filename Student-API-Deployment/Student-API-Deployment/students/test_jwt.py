"""Run python manage.py test students.test_jwt -v 2 in the manage.py folder."""
from datetime import timedelta
from secrets import token_urlsafe

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.urls import reverse
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from .models import Student

User = get_user_model()


class StudentJWTTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.password = token_urlsafe(32)
        cls.owner = User.objects.create_user(username="learner", password=cls.password)
        cls.other = User.objects.create_user(username="other", password=cls.password)
        cls.student = Student.objects.create(
            user=cls.owner, name="Gautam", age=22, email="learner@example.com",
            course="Python", marks=85,
        )
        cls.profile_url = reverse("school:student-me")
        cls.list_url = reverse("school:student-list")
        cls.detail_url = reverse("school:student-detail", args=[cls.student.pk])
        cls.register_url = reverse("student_auth:register")
        cls.login_url = reverse("student_auth:login")
        cls.refresh_url = reverse("student_auth:refresh")
        cls.verify_url = reverse("student_auth:verify")
        cls.logout_url = reverse("student_auth:logout")

    def post(self, url, payload):
        return self.client.post(url, payload, format="json")

    def login_pair(self, username="learner"):
        response = self.post(self.login_url, {"username": username, "password": self.password})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), {"access", "refresh"})
        return response.data

    def bearer(self, access):
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + access)

    def test_registration_has_no_automatic_privileges_or_academic_link(self):
        payload = {
            "username": "newuser", "email": self.student.email,
            "password": self.password, "password_confirm": self.password,
            "is_staff": True, "is_superuser": True, "groups": [1], "student": self.student.pk,
        }
        response = self.post(self.register_url, payload)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(set(response.data), {"id", "username", "email"})
        new = User.objects.get(username="newuser")
        self.assertTrue(new.check_password(self.password))
        self.assertFalse(new.is_staff or new.is_superuser or new.groups.exists())
        self.assertFalse(Student.objects.filter(user=new).exists())
        self.assertEqual(self.post(self.register_url, payload).status_code, 400)
        self.bearer(self.login_pair("newuser")["access"])
        self.assertEqual(self.client.get(self.profile_url).status_code, 404)

    def test_registration_rejects_mismatch_and_weak_password(self):
        for password, confirm, field in [
            (self.password, "wrong", "password_confirm"), ("123", "123", "password")
        ]:
            with self.subTest(field=field):
                response = self.post(self.register_url, {
                    "username": "testnew", "email": "new@example.com",
                    "password": password, "password_confirm": confirm,
                })
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.data)
        self.assertFalse(User.objects.filter(username="testnew").exists())

    def test_wrong_password_is_rejected(self):
        response = self.post(self.login_url, {"username": "learner", "password": "wrong"})
        self.assertEqual(response.status_code, 401)

    def test_profile_access_and_management_denial(self):
        self.assertEqual(self.client.get(self.profile_url).status_code, 401)
        self.bearer(self.login_pair()["access"])
        profile = self.client.get(self.profile_url)
        self.assertEqual(profile.status_code, 200)
        self.assertEqual(profile.data["student"]["id"], self.student.id)
        self.assertEqual(self.client.get(self.list_url).status_code, 403)

    def test_verify_does_not_grant_permissions(self):
        pair = self.login_pair()
        result = self.post(self.verify_url, {"token": pair["access"]})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.data, {})
        self.assertEqual(self.post(self.verify_url, {"token": "invalid"}).status_code, 401)
        self.assertEqual(self.client.get(self.profile_url).status_code, 401)

    def test_tokens_must_be_used_for_their_intended_purpose(self):
        pair = self.login_pair()
        self.bearer(pair["refresh"])
        self.assertEqual(self.client.get(self.profile_url).status_code, 401)
        self.assertEqual(self.post(self.refresh_url, {"refresh": pair["access"]}).status_code, 401)

    def test_expired_access_is_rejected(self):
        access = AccessToken.for_user(self.owner)
        access.set_exp(lifetime=timedelta(seconds=-60))
        self.bearer(str(access))
        self.assertEqual(self.client.get(self.profile_url).status_code, 401)

    def test_rotation_rejects_previous_refresh_token(self):
        old = self.login_pair()
        response = self.post(self.refresh_url, {"refresh": old["refresh"]})
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(response.data["refresh"], old["refresh"])
        self.assertEqual(self.post(self.refresh_url, {"refresh": old["refresh"]}).status_code, 401)
        self.bearer(response.data["access"])
        self.assertEqual(self.client.get(self.profile_url).status_code, 200)
        self.assertEqual(self.post(self.logout_url, {"refresh": response.data["refresh"]}).status_code, 204)

    def test_logout_stops_refresh_but_existing_access_lasts_until_expiry(self):
        pair = self.login_pair()
        data = {"refresh": pair["refresh"]}
        self.bearer(pair["access"])
        self.assertEqual(self.post(self.logout_url, data).status_code, 204)
        self.assertEqual(self.post(self.refresh_url, data).status_code, 401)
        self.assertEqual(self.client.get(self.profile_url).status_code, 200)

    def test_logout_requires_bearer_even_with_a_session(self):
        pair = self.login_pair()
        self.client.force_login(self.owner)
        self.assertEqual(self.post(self.logout_url, {"refresh": pair["refresh"]}).status_code, 401)

    def test_cannot_revoke_another_account_refresh(self):
        other = self.login_pair("other")
        self.bearer(self.login_pair()["access"])
        data = {"refresh": other["refresh"]}
        self.assertEqual(self.post(self.logout_url, data).status_code, 400)
        self.assertEqual(self.post(self.refresh_url, data).status_code, 200)

    def test_logout_rejects_malformed_tokens(self):
        self.bearer(self.login_pair()["access"])
        for body in ({}, {"refresh": "invalid"}):
            self.assertEqual(self.post(self.logout_url, body).status_code, 400)

    def test_disabled_user_loses_access_and_cannot_refresh(self):
        pair = self.login_pair()
        self.owner.is_active = False
        self.owner.save(update_fields=["is_active"])
        self.bearer(pair["access"])
        self.assertEqual(self.client.get(self.profile_url).status_code, 401)
        self.assertEqual(self.post(self.refresh_url, {"refresh": pair["refresh"]}).status_code, 401)

    def test_deleted_user_cannot_refresh(self):
        pair = self.login_pair()
        self.owner.delete()
        self.assertEqual(self.post(self.refresh_url, {"refresh": pair["refresh"]}).status_code, 401)

    def test_permissions_are_read_from_database_on_each_request(self):
        group, _ = Group.objects.get_or_create(name="Teacher")
        group.permissions.set(Permission.objects.filter(
            content_type__app_label="students", content_type__model="student",
            codename__in=["view_student", "change_student"],
        ))
        self.other.groups.add(group)
        self.bearer(self.login_pair("other")["access"])
        self.assertEqual(self.client.get(self.list_url).status_code, 200)
        self.assertEqual(self.client.patch(self.detail_url, {"marks": 94}, format="json").status_code, 200)
        self.assertEqual(self.client.delete(self.detail_url).status_code, 403)
        self.other.groups.remove(group)
        self.assertEqual(self.client.get(self.list_url).status_code, 403)
