"""Local-only interactive JWT demo. Never prints passwords or tokens."""
from getpass import getpass
from http.client import HTTPConnection
import json


def request(method, path, data=None, token=None):
    conn = HTTPConnection("127.0.0.1", 8000, timeout=10)
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if data:
        headers["Content-Type"] = "application/json"
    try:
        conn.request(method, path, body=json.dumps(data) if data else None, headers=headers)
        response = conn.getresponse()
        print(method, path, response.status)
        if response.status == 403:
            raise SystemExit("Assign students.view_student or use your local practice administrator.")
        if response.status != 200:
            raise SystemExit("Check your local server, login and permissions.")
        return json.load(response)
    finally:
        conn.close()


if __name__ == "__main__":
    pair = request("POST", "/api/v1/auth/login/", {
        "username": input("Practice username: "),
        "password": getpass("Practice password: "),
    })
    rows = request("GET", "/api/v1/students/?course=Python", token=pair["access"])
    print("Python students:", rows["count"])
    for student in rows["students"]:
        print(student["name"], student["marks"], student["result"])
