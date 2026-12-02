"""Forwarding /api/... to the core API with the session's access token."""

import json

from tests.conftest import SETTINGS


def test_not_signed_in_is_refused(client):
    assert client.get("/api/me").status_code == 401


def test_request_is_forwarded_with_the_access_token(signed_in, servers):
    response = signed_in.get("/api/companies/ember-roasters/me", params={"page": "2"})
    assert response.status_code == 200
    assert response.json() == {"path": "/companies/ember-roasters/me", "query": "page=2"}
    sent = servers.api_requests[-1]
    assert sent.headers["authorization"] == "Bearer access-1"
    assert "cookie" not in sent.headers  # the session cookie never leaves the gateway


def test_expiring_token_is_refreshed_before_forwarding(signed_in, servers, redis):
    session_key = redis.keys("session:*")[0]
    session = json.loads(redis.get(session_key))
    session["access_expires_at"] = 0  # pretend the 5-minute token has run out
    redis.set(session_key, json.dumps(session))

    signed_in.get("/api/me")
    assert servers.token_requests[-1]["grant_type"] == "refresh_token"
    assert servers.api_requests[-1].headers["authorization"] == "Bearer access-2"


def test_failed_refresh_ends_the_session(signed_in, servers, redis):
    session_key = redis.keys("session:*")[0]
    session = json.loads(redis.get(session_key))
    session["access_expires_at"] = 0
    redis.set(session_key, json.dumps(session))
    servers.refresh_works = False

    assert signed_in.get("/api/me").status_code == 401
    assert not redis.keys("session:*")


def test_changes_from_another_site_are_refused(signed_in, servers):
    response = signed_in.post("/api/companies/ember-roasters/invoices", json={},
                              headers={"Origin": "https://evil.example"})
    assert response.status_code == 403
    assert not servers.api_requests  # never reached the core API


def test_changes_from_our_own_pages_are_forwarded(signed_in, servers):
    response = signed_in.post("/api/companies/ember-roasters/invoices", json={"amount": 10},
                              headers={"Origin": SETTINGS.public_url})
    assert response.status_code == 200
    assert servers.api_requests[-1].method == "POST"


def test_agents_are_forwarded_with_the_access_token(signed_in, servers):
    response = signed_in.post("/agents/runs", json={"company": "ember-roasters", "message": "hi"},
                              headers={"Origin": SETTINGS.public_url})
    assert response.status_code == 200
    assert response.json()["path"] == "/runs"
    sent = servers.agents_requests[-1]
    assert sent.headers["authorization"] == "Bearer access-1"
    assert "cookie" not in sent.headers
    assert not servers.api_requests


def test_agents_need_a_session_and_our_own_pages(client, signed_in, servers):
    assert signed_in.post("/agents/runs", json={}, headers={"Origin": "https://evil.example"}).status_code == 403
    signed_in.cookies.clear()
    assert signed_in.post("/agents/runs", json={}, headers={"Origin": SETTINGS.public_url}).status_code == 401
    assert not servers.agents_requests


def test_agent_studio_reads_and_settings_are_forwarded(signed_in, servers):
    assert signed_in.get("/agents/studio/runs?company=ember-roasters&status=waiting").status_code == 200
    sent = servers.agents_requests[-1]
    assert sent.url.path == "/studio/runs" and sent.url.params["status"] == "waiting"
    response = signed_in.put("/agents/studio/workflows/low-stock?company=ember-roasters",
                             json={"enabled": True, "run_at": "07:30"}, headers={"Origin": SETTINGS.public_url})
    assert response.status_code == 200 and servers.agents_requests[-1].method == "PUT"


def test_metrics_use_route_patterns_not_urls(signed_in, servers):
    signed_in.get("/api/companies/ember-roasters/purchase-orders")
    text = signed_in.get("/metrics").text
    assert 'route="/api/{path:path}",service="gateway"' in text
    assert "ember-roasters" not in text  # no company names in the metrics


def test_metrics_are_not_public_behind_a_load_balancer(client):
    assert client.get("/metrics", headers={"X-Forwarded-For": "203.0.113.7"}).status_code == 404
