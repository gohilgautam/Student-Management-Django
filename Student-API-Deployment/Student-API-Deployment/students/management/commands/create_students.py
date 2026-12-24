"""Run python manage.py create_students 5 on a development database."""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from students.models import Student


class Command(BaseCommand):
    help = "Create missing demo students numbered 1 through COUNT for local practice."

    def add_arguments(self, parser):
        parser.add_argument("count", type=int, help="Last demo number, from 1 to 1000.")

    def handle(self, *args, **options):
        count = options["count"]
        if not 1 <= count <= 1000:
            raise CommandError("Count must be between 1 and 1000.")

        added = 0
        with transaction.atomic():
            for i in range(1, count + 1):
                # A stable, unique email makes repeated runs safe.
                _, created = Student.objects.get_or_create(
                    email=f"demo-{i}@example.test",
                    defaults={
                        "name": f"Demo Student {i}",
                        "age": 18 + (i - 1) % 5,
                        "course": "Python" if i % 2 else "Django",
                        "marks": (i * 20) % 101,
                    },
                )
                if created:
                    added += 1

        self.stdout.write(self.style.SUCCESS(
            f"Created: {added} | Skipped: {count - added}"
        ))
