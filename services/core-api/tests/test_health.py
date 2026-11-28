from fastapi.testclient import TestClient

from app.main import app
from app.shared import health

client = TestClient(app)


def test_health_returns_ok():
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "core-api"


def test_ready_when_database_reachable(monkeypatch):
    monkeypatch.setattr(health, "database_is_reachable", lambda: True)
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json()["database"] == "ok"


def test_not_ready_when_database_unreachable(monkeypatch):
    monkeypatch.setattr(health, "database_is_reachable", lambda: False)
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json()["database"] == "unreachable"
