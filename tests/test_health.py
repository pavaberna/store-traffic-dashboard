"""Füstteszt: a backend elindul, és válaszol az állapotellenőrzésre."""

from fastapi.testclient import TestClient

from backend.main import app


def test_health_returns_ok() -> None:
    """A GET /health 200-as kódot és 'ok' státuszt ad."""
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
