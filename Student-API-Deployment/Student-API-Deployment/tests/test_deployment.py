"""Exercise the same readiness endpoint used by the container and reverse proxy."""
from unittest.mock import patch

import pytest
from django.db import OperationalError


@pytest.mark.django_db
def test_ready(client):
    response = client.get("/healthz/")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert "no-store" in response["Cache-Control"]


def test_database_outage_is_private(client):
    with patch("student_management.urls.connection.cursor",
               side_effect=OperationalError("private connection details")):
        response = client.get("/healthz/")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}
