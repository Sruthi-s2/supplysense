"""Prometheus metrics: counted per endpoint pattern, never per real URL."""

from fastapi.testclient import TestClient

from app.main import app


def test_metrics_are_exposed_per_route_pattern():
    client = TestClient(app)
    client.get("/platform/ai-settings")  # 401: no token
    client.get("/no/such/page/acme-ltd")
    text = client.get("/metrics").text
    assert 'route="/platform/ai-settings",service="core-api",status="401"' in text
    assert 'route="unmatched"' in text and "acme-ltd" not in text
