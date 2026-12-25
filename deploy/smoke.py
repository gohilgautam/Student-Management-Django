"""Run read-only checks against the running Django site with python deploy/smoke.py."""

import argparse
import json
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from urllib.parse import urlsplit


def login_form(html):
    return all(field in html for field in ('name="username"', 'name="password"', 'name="csrfmiddlewaretoken"'))


def health_check(data):
    return data == {"status": "healthy", "database": "connected"}


def api_root(data):
    return isinstance(data, dict) and {"students", "teachers", "courses"} <= data.keys()


def course_list(data):
    # An empty database is valid. Also allow DRF's paginated response.
    return isinstance(data, list) or (isinstance(data, dict) and isinstance(data.get("results"), list))


def access_denied(data):
    return isinstance(data, dict) and "detail" in data


CHECKS = [
    ("/api/health/", (200,), "application/json", health_check),
    ("/login/", (200,), "text/html", login_form),
    ("/static/students/app.css", (200,), "text/css", bool),
    ("/api/v1/", (200,), "application/json", api_root),
    ("/api/v1/permissions/courses/", (200,), "application/json", course_list),
    ("/api/v1/students/", (401, 403), "application/json", access_denied),
]


def check(base, path, statuses, content_type, validate):
    connection = HTTPSConnection if base.scheme == "https" else HTTPConnection
    client = connection(base.hostname, base.port, timeout=5)
    try:
        client.request("GET", base.path.rstrip("/") + path, headers={"Accept": content_type})
        response = client.getresponse()
        if response.status not in statuses:
            expected = " or ".join(map(str, statuses))
            raise ValueError(f"expected HTTP {expected}, got {response.status}")
        actual_type = response.headers.get_content_type()
        if actual_type != content_type:
            raise ValueError(f"expected {content_type}, got {actual_type}")
        body = response.read()
        data = json.loads(body) if content_type == "application/json" else body.decode("utf-8").strip()
        if not validate(data):
            raise ValueError("unexpected response content")
        return response.status
    finally:
        client.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="Site URL (default: %(default)s)")
    args = parser.parse_args()
    try:
        base = urlsplit(args.base_url)
        if base.scheme not in ("http", "https") or not base.hostname or base.username is not None:
            raise ValueError("use an HTTP or HTTPS URL without credentials")
        if base.query or base.fragment:
            raise ValueError("omit the query string and fragment")
    except ValueError as error:
        parser.error(str(error))

    print(f"Checking {args.base_url}")
    failures = 0
    for path, statuses, content_type, validate in CHECKS:
        try:
            status = check(base, path, statuses, content_type, validate)
        except (OSError, HTTPException, ValueError) as error:
            print(f"FAIL  {path}  {error}")
            failures += 1
        else:
            print(f"PASS  {path}  HTTP {status}")
    print(f"{len(CHECKS) - failures}/{len(CHECKS)} checks passed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
