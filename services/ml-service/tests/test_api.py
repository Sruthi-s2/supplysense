

def test_metrics_endpoint():
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)
    client.get("/health")
    assert "http_requests_total" in client.get("/metrics").text
