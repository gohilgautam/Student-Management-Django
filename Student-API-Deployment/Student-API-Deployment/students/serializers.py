"""Student Management System, lesson 11. Input validation and API output."""
from rest_framework import serializers

from .models import Student


class StudentSerializer(serializers.ModelSerializer):
    # These rules apply to both create and update requests.
    age = serializers.IntegerField(min_value=1)
    marks = serializers.IntegerField(min_value=0, max_value=100)
    result = serializers.SerializerMethodField()

    class Meta:
        model = Student
        # Only explicitly listed fields are exposed. Account links stay in admin.
        fields = ["id", "name", "email", "age", "course", "marks", "result"]
        read_only_fields = ["id"]
        # Keep the model's unique email validator and omit email from responses.
        extra_kwargs = {"email": {"write_only": True}}

    def validate_name(self, value):
        # Collapse extra spaces before checking the length and saving.
        name = " ".join(value.split())
        if len(name) < 2:
            raise serializers.ValidationError("Enter at least two characters.")
        return name

    def get_result(self, obj):
        # Calculated when reading a record. No new database column is needed.
        return "Pass" if obj.marks >= 35 else "Fail"


class StudentFilterSerializer(serializers.Serializer):
    """Validate optional query parameters without creating a database row."""

    name = serializers.CharField(required=False, allow_blank=True, max_length=100)
    course = serializers.CharField(required=False, allow_blank=True, max_length=100)
    min_marks = serializers.IntegerField(required=False, min_value=0, max_value=100)
    max_marks = serializers.IntegerField(required=False, min_value=0, max_value=100)

    def validate(self, attrs):
        # Compare two fields after DRF has converted the values to integers.
        if attrs.get("min_marks", 0) > attrs.get("max_marks", 100):
            raise serializers.ValidationError({
                "max_marks": "Maximum marks cannot be below minimum marks."
            })
        return attrs


class StudentProfileSerializer(serializers.Serializer):
    """Read-only response for the signed-in student's own profile."""

    username = serializers.CharField(read_only=True)
    student = StudentSerializer(read_only=True)
