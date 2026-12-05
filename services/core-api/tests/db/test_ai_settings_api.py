"""The two-level cloud AI switch: platform admin makes it available, the company owner opts in."""

import pytest

from tests.db.test_payables_api import as_person, base, client, ok, setup  # noqa: F401  (fixtures)
from tests.tokens import bearer, make_token

pytestmark = pytest.mark.db


def platform_admin(demo):
    return bearer(make_token(demo["priya"], organizations=[], realm_access={"roles": ["platform-admin"]},
                             email="sam@test.example",
                             preferred_username="sam"))


def test_cloud_ai_needs_the_platform_and_the_owner(client, setup):
    priya, maya = as_person(setup, "priya", "ember"), as_person(setup, "maya", "ember")
    settings = f"{base(setup, 'ember')}/ai-settings"
    # Start from "not available" whatever the local database says (the demo turns it on); rolled back after the test.
    ok(client.put("/platform/ai-settings", json={"cloud_enabled": False}, headers=platform_admin(setup)))

    start = ok(client.get(settings, headers=priya))
    assert (start["use_cloud"], start["cloud_opt_in"], start["can_change"]) == (False, False, True)
    assert start["provider"] == "Local model (Qwen)"

    opted = ok(client.put(settings, json={"cloud_opt_in": True}, headers=priya))
    assert (opted["cloud_opt_in"], opted["use_cloud"]) == (True, False)  # the platform has not made it available

    ok(client.put("/platform/ai-settings", json={"cloud_enabled": True}, headers=platform_admin(setup)))
    now = ok(client.get(settings, headers=priya))
    assert (now["use_cloud"], now["provider"]) == (True, "Cloud model")

    ok(client.put("/platform/ai-settings", json={"cloud_enabled": False}, headers=platform_admin(setup)))
    assert ok(client.get(settings, headers=priya))["use_cloud"] is False  # withdrawn for everyone at once


def test_only_owners_and_platform_admins_change_the_switches(client, setup):
    dana = as_person(setup, "dana", "ember")  # AR at Ember
    assert client.put(f"{base(setup, 'ember')}/ai-settings", json={"cloud_opt_in": True}, headers=dana).status_code == 403
    assert ok(client.get(f"{base(setup, 'ember')}/ai-settings", headers=dana))["can_change"] is False
    assert client.put("/platform/ai-settings", json={"cloud_enabled": True}, headers=dana).status_code == 403
    assert client.get("/platform/ai-settings", headers=dana).status_code == 403


def test_the_agents_read_only_identity(client, setup, monkeypatch):
    """Scheduled workflows read as a read-only agent member; any change is refused (ADR 0005)."""
    from app.config import settings

    url = f"{base(setup, 'ember')}/collections"
    agent = {"X-Agent-Token": "agents-secret"}
    assert client.get(url, headers=agent).status_code == 401  # turned off while no token is configured

    monkeypatch.setattr(settings, "agents_token", "agents-secret")
    assert ok(client.get(url, headers=agent))["invoices"] == []
    assert ok(client.get(f"{base(setup, 'ember')}/ai-settings", headers=agent))["company_name"].startswith("Ember Roasters")
    assert client.post(f"{url}/reminders/run", headers=agent).status_code == 403  # reading only
    assert client.get(url, headers={"X-Agent-Token": "wrong"}).status_code == 401
    assert client.get("/companies/no-such-company/collections", headers=agent).status_code == 404
