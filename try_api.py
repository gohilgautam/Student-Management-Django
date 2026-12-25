"""Run python try_api.py to see the local Django API's public JSON responses."""

import json
import sys
from http.client import HTTPConnection, HTTPException


def main():
    api = HTTPConnection("127.0.0.1", 8000, timeout=5)
    try:
        for path in ("/api/v1/permissions/public/", "/api/v1/"):
            api.request("GET", path, headers={"Accept": "application/json"})
            response = api.getresponse()
            print(f"GET {path} -> HTTP {response.status}")
            if response.status != 200:
                print(response.reason, file=sys.stderr)
                return 1
            data = json.load(response)
            print(json.dumps(data, indent=2))
    except (OSError, HTTPException) as error:
        print(f"Check that Django is running at http://127.0.0.1:8000/ ({error})", file=sys.stderr)
        return 1
    except (json.JSONDecodeError, UnicodeDecodeError):
        print(f"Expected a JSON response from {path}.", file=sys.stderr)
        return 1
    finally:
        api.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
