"""Run python manage.py test students.test_management_commands -v 2"""
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError
from django.db.models.signals import post_save
from django.test import TestCase

from students.models import Student


class ManagementCommandTests(TestCase):
    def run_command(self, *args):
        out = StringIO()
        call_command(*args, stdout=out, no_color=True)
        return out.getvalue()

    def csv_file(self, rows):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "students.csv"
        path.write_text("name,email,age,course,marks\n" + rows, encoding="utf-8-sig")
        return str(path)

    def test_repeat_does_not_duplicate(self):
        self.run_command("create_students", "3")
        output = self.run_command("create_students", "3")
        self.assertIn("Created: 0 | Skipped: 3", output)
        self.assertEqual(Student.objects.count(), 3)

    def test_invalid_count(self):
        for count in ("0", "-1", "1001"):
            with self.assertRaises(CommandError):
                self.run_command("create_students", count)

    def test_empty_report(self):
        self.assertIn("No students found", self.run_command("student_report"))

    def test_report_course_and_pass_boundary(self):
        path = self.csv_file(
            "Asha Shah,asha@example.test,20,Python,85\n"
            "Ravi Patel,ravi@example.test,21,Django,34\n"
            "Neha Joshi,neha@example.test,22,Python,35\n"
        )
        self.run_command("import_students", path)
        self.assertEqual(self.run_command("student_report").splitlines(),
                         ["Total: 3", "Passed: 2", "Failed: 1", "Average marks: 51.33"])
        output = self.run_command("student_report", "--course", "python")
        self.assertIn("Passed: 2", output)
        self.assertIn("Average marks: 60.00", output)

    def test_dry_run_and_save_signals(self):
        path = self.csv_file("Asha Shah,asha@example.test,20,Python,85\n")
        events = []

        def record(sender, instance, created, **kwargs):
            events.append((instance.name, created))

        post_save.connect(record, sender=Student)
        self.addCleanup(post_save.disconnect, record, sender=Student)
        self.run_command("import_students", path, "--dry-run")
        self.assertFalse(Student.objects.exists())
        self.assertEqual(events, [])
        self.run_command("import_students", path)
        self.assertEqual(events, [("Asha Shah", True)])

    def test_invalid_second_row(self):
        path = self.csv_file("Asha Shah,a@example.test,20,Python,85\n"
                             "Ravi Patel,r@example.test,21,Django,101\n")
        with self.assertRaisesRegex(CommandError, "Line 3: marks"):
            self.run_command("import_students", path)
        self.assertFalse(Student.objects.exists())

    def test_duplicate_in_file(self):
        path = self.csv_file("Asha Shah,a@example.test,20,Python,85\n"
                             "Ravi Patel,A@example.test,21,Django,34\n")
        with self.assertRaisesRegex(CommandError, "duplicate email"):
            self.run_command("import_students", path)
        self.assertFalse(Student.objects.exists())

    def test_existing_email(self):
        path = self.csv_file("Asha Shah,a@example.test,20,Python,85\n")
        self.run_command("import_students", path)
        with self.assertRaisesRegex(CommandError, "email"):
            self.run_command("import_students", path)
        self.assertEqual(Student.objects.count(), 1)

    def test_rollback_on_second_save(self):
        path = self.csv_file("Asha Shah,a@example.test,20,Python,85\n"
                             "Ravi Patel,r@example.test,21,Django,34\n")

        def fail_second(sender, instance, **kwargs):
            if instance.name == "Ravi Patel":
                raise IntegrityError("Simulated failure")

        post_save.connect(fail_second, sender=Student)
        self.addCleanup(post_save.disconnect, fail_second, sender=Student)
        with self.assertRaisesRegex(CommandError, "rolled back"):
            self.run_command("import_students", path)
        self.assertFalse(Student.objects.exists())

    def test_empty_and_malformed_csv(self):
        for rows in ("", "Only,two\n", "Asha,a@example.test,20,Python,85,extra\n"):
            with self.assertRaises(CommandError):
                self.run_command("import_students", self.csv_file(rows))
