from django.db import migrations, models


def copy_student_names(apps, schema_editor):
    database = schema_editor.connection.alias
    ActivityLog = apps.get_model("students", "ActivityLog")
    Student = apps.get_model("students", "Student")
    students = Student.objects.using(database).filter(pk=models.OuterRef("student_id"))
    ActivityLog.objects.using(database).update(
        student_name=models.Subquery(students.values("name"))
    )


class Migration(migrations.Migration):
    dependencies = [
        ("students", "0007_activitylog"),
    ]

    operations = [
        migrations.RenameField(
            model_name="activitylog", old_name="created_at", new_name="timestamp",
        ),
        migrations.AlterModelOptions(
            name="activitylog", options={"ordering": ["-timestamp"]},
        ),
        migrations.AddField(
            model_name="activitylog",
            name="student_name",
            field=models.CharField(default="", max_length=100),
            preserve_default=False,
        ),
        migrations.RunPython(copy_student_names, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="activitylog", name="student", field=models.PositiveBigIntegerField(),
        ),
        migrations.RenameField(
            model_name="activitylog", old_name="student", new_name="student_id",
        ),
        migrations.AlterField(
            model_name="activitylog",
            name="action",
            field=models.CharField(
                max_length=20,
                choices=[("CREATED", "Created"), ("UPDATED", "Updated"), ("DELETED", "Deleted")],
            ),
        ),
        migrations.RemoveField(model_name="activitylog", name="description"),
    ]
