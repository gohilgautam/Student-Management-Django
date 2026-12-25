from django.db import migrations


def remove_legacy_student_grants(apps, schema_editor):
    database = schema_editor.connection.alias
    groups = apps.get_model("auth", "Group").objects.using(database)
    allowed_permissions = {
        "Principal": ("view_student",),
        "Student": (),
        "Teacher": ("view_student", "change_student"),
    }
    for group in groups.filter(name__in=allowed_permissions):
        extra_permissions = group.permissions.filter(
            content_type__app_label="students",
            content_type__model="student",
        ).exclude(codename__in=allowed_permissions[group.name])
        group.permissions.remove(*extra_permissions)


class Migration(migrations.Migration):
    dependencies = [("students", "0004_assign_teachers")]

    operations = [migrations.RunPython(remove_legacy_student_grants, migrations.RunPython.noop)]
