"""Team & roles (owners and admins) and the platform admin's company list."""

import pytest

from tests.db.test_ai_settings_api import platform_admin
from tests.db.test_payables_api import as_person, base, client, ok, setup  # noqa: F401  (fixtures)

pytestmark = pytest.mark.db


def team(client, demo, company, person):
    return client.get(f"{base(demo, company)}/team", headers=as_person(demo, person, company))


def test_owner_sees_members_roles_and_limits(client, setup):
    body = ok(team(client, setup, "ember", "priya"))
    assert [(m["name"], m["roles"], m["is_you"]) for m in body["members"]] == [
        ("Dana", ["ar", "sales"], False), ("Priya", ["owner"], True)]
    limits = {(l["role"], l["setting"]): float(l["value"]) for l in body["limits"]}
    assert limits == {("buyer", "po_approval_limit"): 1000, ("ap", "payment_approval_limit"): 1000,
                      ("ap", "price_tolerance_percent"): 2, ("ar", "credit_note_limit"): 500}
    assert body["can_manage"] is True
    assert ok(team(client, setup, "ember", "dana"))["can_manage"] is False  # members can look, not change


def test_owner_changes_roles_and_others_cannot(client, setup):
    priya, dana = as_person(setup, "priya", "ember"), as_person(setup, "dana", "ember")
    url = f"{base(setup, 'ember')}/team/{setup['dana']}/roles"
    changed = ok(client.put(url, json={"roles": ["ap", "buyer"]}, headers=priya))
    assert next(m for m in changed["members"] if m["name"] == "Dana")["roles"] == ["ap", "buyer"]
    assert client.put(url, json={"roles": ["owner"]}, headers=dana).status_code == 403
    gone = ok(client.put(url, json={"roles": []}, headers=priya))
    assert [m["name"] for m in gone["members"]] == ["Priya"]
    assert client.get(f"{base(setup, 'ember')}/me", headers=dana).status_code == 403  # no roles left
    back = ok(client.put(url, json={"roles": ["viewer"]}, headers=priya))  # a removed role comes back
    assert next(m for m in back["members"] if m["name"] == "Dana")["roles"] == ["viewer"]


def test_owners_are_protected(client, setup):
    priya = as_person(setup, "priya", "ember")
    own = f"{base(setup, 'ember')}/team/{setup['priya']}/roles"
    assert client.put(own, json={"roles": ["admin"]}, headers=priya).status_code == 409  # last owner
    # At Corner Cup Priya is admin, not owner: she manages roles but cannot hand out "owner".
    priya_corner = as_person(setup, "priya", "corner")
    maya = f"{base(setup, 'corner')}/team/{setup['maya']}/roles"
    assert client.put(maya, json={"roles": ["owner"]}, headers=priya_corner).status_code == 403
    ok(client.put(maya, json={"roles": ["ap"]}, headers=priya_corner))


def test_limits_can_be_changed_by_owners(client, setup):
    priya, dana = as_person(setup, "priya", "ember"), as_person(setup, "dana", "ember")
    url = f"{base(setup, 'ember')}/role-settings/buyer/po_approval_limit"
    body = ok(client.put(url, json={"value": 2500}, headers=priya))
    assert float(next(l for l in body["limits"] if l["setting"] == "po_approval_limit")["value"]) == 2500
    assert client.put(url, json={"value": 1}, headers=dana).status_code == 403
    tolerance = f"{base(setup, 'ember')}/role-settings/ap/price_tolerance_percent"
    assert client.put(tolerance, json={"value": 150}, headers=priya).status_code == 422
    assert client.put(f"{base(setup, 'ember')}/role-settings/ap/nope", json={"value": 1},
                      headers=priya).status_code == 404


def test_platform_admin_lists_and_suspends_companies(client, setup):
    admin, priya = platform_admin(setup), as_person(setup, "priya", "ember")
    companies = {c["alias"]: c for c in ok(client.get("/platform/companies", headers=admin))}
    ember = companies[setup["alias_ember"]]
    assert (ember["status"], ember["members"]) == ("active", 2)
    assert client.get("/platform/companies", headers=priya).status_code == 403

    url = f"/platform/companies/{setup['alias_ember']}/status"
    ok(client.put(url, json={"status": "suspended"}, headers=admin))
    assert client.get(f"{base(setup, 'ember')}/me", headers=priya).status_code == 403
    ok(client.put(url, json={"status": "active"}, headers=admin))
    assert client.get(f"{base(setup, 'ember')}/me", headers=priya).status_code == 200
    assert client.put(url, json={"status": "suspended"}, headers=priya).status_code == 403
