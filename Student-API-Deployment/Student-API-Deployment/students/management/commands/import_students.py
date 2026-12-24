"""Run python manage.py import_students student_import_demo.csv --dry-run"""
import csv

from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction

from students.serializers import StudentSerializer

COLUMNS = ["name", "email", "age", "course", "marks"]


class Command(BaseCommand):
    help = "Validate a small student CSV and optionally insert all rows together."

    def add_arguments(self, parser):
        parser.add_argument("path", help="Path to a UTF-8 CSV file.")
        parser.add_argument("--dry-run", action="store_true", help="Validate only.")

    def handle(self, *args, **options):
        # Validate every row before saving any student or triggering save signals.
        pending = []
        seen = set()
        try:
            with open(options["path"], encoding="utf-8-sig", newline="") as file:
                rows = csv.DictReader(file, strict=True)
                if rows.fieldnames != COLUMNS:
                    raise CommandError("Expected header: " + ",".join(COLUMNS))

                for row in rows:
                    line = rows.line_num
                    if None in row or None in row.values():
                        raise CommandError(f"Line {line}: expected five values.")

                    serializer = StudentSerializer(data=row)
                    if not serializer.is_valid():
                        messages = []
                        for field, errors in serializer.errors.items():
                            messages.append(f"{field}: {errors[0]}")
                        raise CommandError(f"Line {line}: " + " | ".join(messages))

                    # The serializer checks the database. This set checks the file.
                    email = serializer.validated_data["email"].casefold()
                    if email in seen:
                        raise CommandError(f"Line {line}: duplicate email in CSV.")
                    seen.add(email)
                    pending.append(serializer)

        except (OSError, UnicodeError, csv.Error) as exc:
            raise CommandError(f"Cannot read CSV: {exc}") from exc

        if not pending:
            raise CommandError("The CSV contains no student records.")

        if options["dry_run"]:
            self.stdout.write(f"Valid rows: {len(pending)} | Saved: 0")
            return

        try:
            with transaction.atomic():
                for serializer in pending:
                    serializer.save()
        except IntegrityError as exc:
            raise CommandError("Database conflict. Import rolled back.") from exc

        self.stdout.write(self.style.SUCCESS(f"Imported: {len(pending)}"))
