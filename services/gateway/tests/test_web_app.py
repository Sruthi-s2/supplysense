"""Pages of the web app are fetched from the web container; /auth, /api and /health are not."""

from tests.conftest import SETTINGS


def test_pages_come_from_the_web_app(client, servers):
    response = client.get("/c/ember-roasters")
    assert response.status_code == 200
    assert "SupplySense" in response.text
    assert servers.web_requests[-1].url.path == "/c/ember-roasters"
    assert response.headers["content-security-policy"] == "default-src 'self'"  # browser protections kept
    assert "server" not in response.headers or response.headers["server"] != "nginx"  # internal details dropped


def test_gateway_routes_are_not_sent_to_the_web_app(client, servers):
    client.get("/health")
    client.get("/auth/session")
    client.get("/api/me")
    assert servers.web_requests == []


def test_dev_server_origin_is_allowed_for_changes(signed_in, servers):
    response = signed_in.post("/api/companies/ember-roasters/invoices", json={},
                              headers={"Origin": "http://localhost:5173"})
    assert response.status_code == 200
    assert SETTINGS.allowed_origins == {"http://localhost:8000", "http://localhost:5173"}
