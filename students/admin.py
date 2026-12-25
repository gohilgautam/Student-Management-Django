from django.contrib import admin

from .models import ActivityLog, Student
from .services import complete_course


@admin.register(Student)
class StudentAdmin(admin.ModelAdmin):
    list_display = ["name", "user", "assigned_teacher", "course"]
    search_fields = ["name", "email"]
    actions = ["mark_course_completed"]

    @admin.action(permissions=["change"], description="Mark primary course completed")
    def mark_course_completed(self, request, queryset):
        for student in queryset:
            complete_course(student)


@admin.register(ActivityLog)
class ActivityLogAdmin(admin.ModelAdmin):
    list_display = ["id", "student_id", "student_name", "action", "timestamp"]
    list_filter = ["action", "timestamp"]
    search_fields = ["student_name"]
    readonly_fields = ["student_id", "student_name", "action", "course_name", "timestamp"]

    def has_add_permission(self, request):
        return False
