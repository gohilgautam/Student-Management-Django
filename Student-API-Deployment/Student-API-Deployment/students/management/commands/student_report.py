"""Run python manage.py student_report --course Python"""
from django.core.management.base import BaseCommand
from django.db.models import Avg, Count, Q

from students.models import Student


class Command(BaseCommand):
    help = "Show the number of students, pass/fail counts and average marks."

    def add_arguments(self, parser):
        parser.add_argument("--course", help="Include only this course.")

    def handle(self, *args, **options):
        students = Student.objects.all()
        if options["course"]:
            students = students.filter(course__iexact=options["course"].strip())

        # Match StudentSerializer.get_result: a score of 35 is a pass.
        stats = students.aggregate(
            total=Count("pk"),
            passed=Count("pk", filter=Q(marks__gte=35)),
            average=Avg("marks"),
        )
        if stats["total"] == 0:
            self.stdout.write(self.style.WARNING("No students found."))
            return

        failed = stats["total"] - stats["passed"]
        self.stdout.write(f"Total: {stats['total']}")
        self.stdout.write(f"Passed: {stats['passed']}")
        self.stdout.write(f"Failed: {failed}")
        self.stdout.write(f"Average marks: {stats['average']:.2f}")
