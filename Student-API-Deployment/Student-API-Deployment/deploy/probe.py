"""Container-local readiness check. The public HTTPS probe is a separate check."""
import http.client
import json
import os
import sys

headers = {"Host": "127.0.0.1"}
if os.environ.get("APP_ENV") == "production":
    headers = {"Host": os.environ["SITE_HOST"], "X-Forwarded-Proto": "https"}
conn = http.client.HTTPConnection("127.0.0.1", 8000, timeout=7)
try:
    conn.request("GET", "/healthz/", headers=headers)
    response = conn.getresponse()
    if response.status != 200 or json.load(response) != {"status": "ok"}:
        sys.exit(1)
finally:
    conn.close()
