"""/partner-api/...: a partner's own system calls with an API key; no session, no cookie, rate-limited per key."""

from tests.conftest import SETTINGS


def test_a_call_without_a_key_never_reaches_the_core_api(client, servers):
    response = client.get("/partner-api/v1/me")
    assert response.status_code == 401
    assert not servers.api_requests


def test_the_key_and_idempotency_key_are_forwarded_but_cookies_are_not(client, servers):
    client.cookies.set(SETTINGS.cookie_name, "someone-elses-session")
    response = client.post("/partner-api/v1/orders", json={"order_reference": "BD-1"},
                           headers={"X-API-Key": "ssk_abc_secret", "Idempotency-Key": "try-1"})
    assert response.status_code == 200
    sent = servers.api_requests[-1]
    assert sent.url.path == "/partner-api/v1/orders"
    assert sent.headers["x-api-key"] == "ssk_abc_secret" and sent.headers["idempotency-key"] == "try-1"
    assert "cookie" not in sent.headers and "authorization" not in sent.headers


def test_calls_are_limited_per_key(client, servers):
    for _ in range(SETTINGS.partner_api_per_minute):
        assert client.get("/partner-api/v1/me", headers={"X-API-Key": "ssk_a_1"}).status_code == 200
    limited = client.get("/partner-api/v1/me", headers={"X-API-Key": "ssk_a_1"})
    assert limited.status_code == 429 and limited.headers["retry-after"] == "60"
    assert client.get("/partner-api/v1/me", headers={"X-API-Key": "ssk_b_2"}).status_code == 200  # other keys go on
