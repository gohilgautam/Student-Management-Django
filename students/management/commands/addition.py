from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Add two example numbers."

    def handle(self, *args, **options):
        a = 20
        b = 33
        self.stdout.write(f"Total : {a + b}")
