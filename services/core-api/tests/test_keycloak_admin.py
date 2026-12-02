"""The exact Keycloak admin calls an invitation makes (no Keycloak needed)."""

import json
from unittest import mock

from app.shared.keycloak_admin import KeycloakAdmin


class Response:
    def __init__(self, body=b"", headers=None):
        self.body, self.headers = body, headers or {}

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_invite_creates_the_user_joins_the_organization_and_emails_a_password_link():
    calls = []

    def urlopen(request, timeout):
        calls.append((request.get_method(), request.full_url, request.data))
        url = request.full_url
        if url.endswith("/token"):
            return Response(json.dumps({"access_token": "t"}).encode())
        if "/users?" in url:
            return Response(b"[]")
        if url.endswith("/users"):
            return Response(headers={"Location": "http://kc/admin/realms/r/users/new-id"})
        return Response()

    admin = KeycloakAdmin("http://kc", "r", "supplysense-core-api", "secret", "supplysense-web", "http://app")
    with mock.patch("urllib.request.urlopen", urlopen):
        assert admin.invite("org-1", "sam@x.example", "Sam", "Lee") == ("new-id", True)
    methods = [(m, u.split("?")[0].replace("http://kc", "")) for m, u, _ in calls]
    assert methods == [
        ("POST", "/realms/r/protocol/openid-connect/token"),
        ("GET", "/admin/realms/r/users"),
        ("POST", "/admin/realms/r/users"),
        ("POST", "/admin/realms/r/organizations/org-1/members"),
        ("PUT", "/admin/realms/r/users/new-id/execute-actions-email"),
    ]
    created = json.loads(calls[2][2])
    assert created["username"] == "sam@x.example" and created["requiredActions"] == ["UPDATE_PASSWORD"]
    assert calls[3][2] == b'"new-id"'
    assert "lifespan=259200" in calls[4][1] and json.loads(calls[4][2]) == ["UPDATE_PASSWORD"]


def test_a_half_finished_invite_sends_the_password_email_again():
    calls = []

    def urlopen(request, timeout):
        calls.append((request.get_method(), request.full_url))
        if request.full_url.endswith("/token"):
            return Response(json.dumps({"access_token": "t"}).encode())
        if "/users?" in request.full_url:
            return Response(json.dumps([{"id": "u-1", "requiredActions": ["UPDATE_PASSWORD"]}]).encode())
        return Response()

    admin = KeycloakAdmin("http://kc", "r", "c", "s", "w", "http://app")
    with mock.patch("urllib.request.urlopen", urlopen):
        assert admin.invite("org-1", "sam@x.example", "Sam", "Lee") == ("u-1", True)
    assert calls[-1][0] == "PUT" and "execute-actions-email" in calls[-1][1]
    assert not any(m == "POST" and u.endswith("/users") for m, u in calls)  # no second user


def test_onboarding_creates_the_company_organization():
    calls = []

    def urlopen(request, timeout):
        calls.append((request.get_method(), request.full_url, request.data))
        if request.full_url.endswith("/token"):
            return Response(json.dumps({"access_token": "t"}).encode())
        return Response(headers={"Location": "http://kc/admin/realms/r/organizations/org-9"})

    admin = KeycloakAdmin("http://kc", "r", "c", "s", "w", "http://app")
    with mock.patch("urllib.request.urlopen", urlopen):
        assert admin.create_organization("harbour-foods", "Harbour Foods") == "org-9"
    sent = json.loads(calls[1][2])
    assert (calls[1][0], sent["alias"], sent["name"], sent["enabled"]) == ("POST", "harbour-foods", "Harbour Foods", True)


def test_an_organization_left_by_an_earlier_attempt_is_reused():
    import io
    import urllib.error

    def urlopen(request, timeout):
        url = request.full_url
        if url.endswith("/token"):
            return Response(json.dumps({"access_token": "t"}).encode())
        if request.get_method() == "POST":
            raise urllib.error.HTTPError(url, 409, "Conflict", {}, io.BytesIO(b"exists"))
        return Response(json.dumps([{"id": "other", "alias": "harbour"}, {"id": "org-7", "alias": "harbour-foods"}]).encode())

    admin = KeycloakAdmin("http://kc", "r", "c", "s", "w", "http://app")
    with mock.patch("urllib.request.urlopen", urlopen):
        assert admin.create_organization("harbour-foods", "Harbour Foods") == "org-7"
