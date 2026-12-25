from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Display student status."

    def add_arguments(self, parser):
        parser.add_argument("name")
        parser.add_argument("--active", action="store_true")

    def handle(self, *args, **options):
        status = "Active" if options["active"] else "inactive"
        self.stdout.write(f"{options['name']} is {status}")
