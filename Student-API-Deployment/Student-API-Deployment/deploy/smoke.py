"""Read-only checks for a local or public base URL. Python standard library only."""
import argparse
import json
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

parser = argparse.ArgumentParser()
parser.add_argument("base_url", nargs="?", default="http://127.0.0.1:8000")
base = parser.parse_args().base_url.rstrip("/")
parts = urlparse(base)
if parts.scheme != "https" and not (parts.scheme == "http" and parts.hostname in {"localhost", "127.0.0.1"}):
    parser.error("Use HTTPS for public endpoints.")

for path, code in [("/healthz/", 200), ("/api/v1/students/", 401),
                   ("/static/admin/css/base.css", 200)]:
    try:
        response = urlopen(Request(base + path, headers={"Accept": "*/*"}), timeout=10)
    except HTTPError as exc:
        response = exc
    with response:
        if response.status != code or response.geturl() != base + path:
            raise SystemExit(f"{path} expected {code} without redirects, received {response.status}")
        body = response.read()
        if path == "/healthz/" and json.loads(body) != {"status": "ok"}:
            raise SystemExit("Unexpected health response.")
        if path.endswith(".css") and (response.headers.get_content_type() != "text/css" or not body):
            raise SystemExit("Admin CSS missing.")
        if code == 401 and not response.headers.get("WWW-Authenticate", "").startswith("Bearer"):
            raise SystemExit("Expected a Bearer authentication challenge.")
        print(f"PASS  {code}  {path}")
