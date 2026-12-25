from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Preview the number of students to create."

    def add_arguments(self, parser):
        parser.add_argument("count", type=int)

    def handle(self, *args, **options):
        count = options["count"]
        if count <= 0:
            raise CommandError("Count must be greater than zero")

        self.stdout.write(self.style.SUCCESS(f"Creating {count} students"))
