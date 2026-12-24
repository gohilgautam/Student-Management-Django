"""Run once per environment. No packages required, no secret values printed."""
import argparse
from getpass import getpass
import os
from pathlib import Path
import re
from secrets import token_urlsafe

parser = argparse.ArgumentParser()
parser.add_argument("--production", action="store_true",
                    help="On the Linux host, prompt for the real domain and RDS connection.")
prod = parser.parse_args().production
root = Path(__file__).resolve().parent
file = root / (".env.prod" if prod else ".env")
if file.exists():
    raise SystemExit(f"{file.name} already exists. Keeping the current keys and password.")

values = {
    "DJANGO_SECRET_KEY": token_urlsafe(64),
    "JWT_SIGNING_KEY": token_urlsafe(64),
}
if prod:
    values["SITE_HOST"] = input("Public DNS name (e.g. api.yoursite.in): ").strip().lower()
    values["DB_HOST"] = input("RDS endpoint, without port: ").strip().lower()
    for key in ("SITE_HOST", "DB_HOST"):
        if not re.fullmatch(r"(?:[a-z0-9][a-z0-9-]*\.)+[a-z]{2,}", values[key]):
            raise SystemExit("Use plain DNS names, without a scheme, port, or path.")
    values["DB_NAME"] = input("Existing application database [student_db]: ").strip() or "student_db"
    values["DB_USER"] = input("Application database role [student_app]: ").strip() or "student_app"
    values["DB_PORT"] = "5432"
    values["DB_PASSWORD"] = getpass("Password for the application role: ")
    if any(not value or value.strip() != value or "\n" in value or "\r" in value
           for value in values.values()):
        raise SystemExit("Values must be nonempty, single lines without outer whitespace.")
else:
    values["DB_PASSWORD"] = token_urlsafe(32)

# The production Compose file uses raw env_file format to preserve $ in passwords.
with os.fdopen(os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
               "w", encoding="utf-8", newline="\n") as stream:
    for key, value in values.items():
        stream.write(f"{key}={value}\n")
print(f"Created {file.name}. Keep this file private and outside Git.")
