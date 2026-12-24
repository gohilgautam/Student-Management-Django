"""Run from the directory containing manage.py with python -m pytest -v.

Requires pytest and pytest-django. The project settings expect JWT_SIGNING_KEY
in your environment. Use a temporary test key, never a production secret.
"""

import pytest
from django.contrib.auth.models import Permission
from django.urls import reverse
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from students.models import Student
from students.serializers import StudentSerializer


# 1. Unit tests. Constructing an unsaved Student requires no database.
@pytest.mark.unit
@pytest.mark.parametrize(
    "marks, expected",
    [
        (0, "Fail"),
        (34, "Fail"),
        # Changing >= 35 to > 35 breaks exactly this case.
        pytest.param(35, "Pass", marks=pytest.mark.regression, id="pass-at-35"),
        (36, "Pass"),
        (100, "Pass"),
    ],
)
def test_result(marks, expected):
    student = Student(marks=marks)                       # Arrange
    actual = StudentSerializer().get_result(student)     # Act
    assert actual == expected                            # Assert


@pytest.mark.unit
def test_name_normalization():
    assert StudentSerializer().validate_name("  Asha    Shah ") == "Asha Shah"


@pytest.mark.unit
@pytest.mark.parametrize("marks", [-1, 101])
def test_invalid_marks(marks):
    # Validate only marks, just as a partial update would.
    serializer = StudentSerializer(
        Student(marks=65), data={"marks": marks}, partial=True
    )
    with pytest.raises(ValidationError) as exc:
        serializer.is_valid(raise_exception=True)
    assert "marks" in exc.value.detail


# 2. Reusable setup. The db fixture gives each requesting test isolated data.
@pytest.fixture
def student(db):
    return Student.objects.create(
        name="Asha Shah", email="asha@example.test",
        age=21, course="Python", marks=70,
    )


# 3. Integration tests. Both also protect against regressions.
@pytest.mark.integration
@pytest.mark.regression
def test_learner_cannot_change_own_marks(student, django_user_model):
    learner = django_user_model.objects.create_user(username="learner")
    student.user = learner
    student.save(update_fields=["user"])
    client = APIClient()
    # Supply a signed-in user so the test can focus on authorization.
    client.force_authenticate(user=learner)
    url = reverse("school:student-detail", args=[student.pk])

    response = client.patch(url, {"marks": 100}, format="json")

    assert response.status_code == 403
    student.refresh_from_db()
    assert student.marks == 70


@pytest.mark.integration
@pytest.mark.regression
def test_zero_is_a_valid_maximum(student, django_user_model):
    # The fixture student scored 70. Only the second student should match.
    zero = Student.objects.create(
        name="Dev Patel", email="dev@example.test",
        age=20, course="Django", marks=0,
    )
    viewer = django_user_model.objects.create_user(username="viewer")
    viewer.user_permissions.add(Permission.objects.get(
        content_type__app_label="students", codename="view_student"
    ))
    client = APIClient()
    client.force_authenticate(user=viewer)

    response = client.get(reverse("school:student-list"), {"max_marks": 0})

    assert response.status_code == 200
    assert response.data["count"] == 1
    assert [row["id"] for row in response.data["students"]] == [zero.pk]
