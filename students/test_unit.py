from unittest.mock import patch

import pytest

from .models import Student
from .serializers import StudentFilterSerializer, StudentSerializer
from .services import check_result, complete_course


def test_below_passing_mark_does_not_send_pass_signal():
    student = Student(marks=34)
    with patch("students.services.student_passed.send") as send:
        assert check_result(student, student.marks) == "FAIL"
        send.assert_not_called()


def test_passing_mark_sends_pass_signal_once():
    student = Student(marks=35)
    with patch("students.services.student_passed.send") as send:
        assert check_result(student, student.marks) == "PASS"
        send.assert_called_once_with(sender=Student, student=student, marks=35)


def test_unsaved_student_cannot_complete_course():
    with pytest.raises(ValueError, match="Save the student"):
        complete_course(Student(course="Python"))


def test_equal_marks_limits_allow_an_exact_score():
    filters = StudentFilterSerializer(data={"min_marks": "70", "max_marks": "70"})
    assert filters.is_valid(), filters.errors
    assert filters.validated_data == {"min_marks": 70, "max_marks": 70}


def test_reversed_marks_limits_are_rejected():
    filters = StudentFilterSerializer(data={"min_marks": 71, "max_marks": 70})
    assert not filters.is_valid()
    assert "non_field_errors" in filters.errors


@pytest.mark.parametrize("age", [17, 61])
def test_student_age_outside_allowed_range_is_rejected(age):
    serializer = StudentSerializer(data={"age": age}, partial=True)
    assert not serializer.is_valid()
    assert "age" in serializer.errors


@pytest.mark.parametrize("age", [18, 60])
def test_student_age_limits_are_inclusive(age):
    serializer = StudentSerializer(data={"age": age}, partial=True)
    assert serializer.is_valid(), serializer.errors


def test_advanced_python_age_update_checks_existing_course():
    student = Student(course="Advanced Python", age=22)
    serializer = StudentSerializer(student, data={"age": 20}, partial=True)
    assert not serializer.is_valid()
    assert "age" in serializer.errors


@pytest.mark.parametrize("age", [21, 22])
def test_advanced_python_course_update_checks_existing_age(age):
    student = Student(course="Python", age=age)
    serializer = StudentSerializer(student, data={"course": "Advanced Python"}, partial=True)
    valid = serializer.is_valid()
    assert valid, serializer.errors
