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
        if "/organizations?" in url:
            return Response(json.dumps([{"id": "org-1", "alias": "ember"}]).encode())
        return Response()

    admin = KeycloakAdmin("http://kc", "r", "supplysense-core-api", "secret", "supplysense-web", "http://app")
    with mock.patch("urllib.request.urlopen", urlopen):
        assert admin.invite("ember", "sam@x.example", "Sam", "Lee") == ("new-id", True)
    methods = [(m, u.split("?")[0].replace("http://kc", "")) for m, u, _ in calls]
    assert methods == [
        ("POST", "/realms/r/protocol/openid-connect/token"),
        ("GET", "/admin/realms/r/users"),
        ("POST", "/admin/realms/r/users"),
        ("GET", "/admin/realms/r/organizations"),
        ("POST", "/admin/realms/r/organizations/org-1/members"),
        ("PUT", "/admin/realms/r/users/new-id/execute-actions-email"),
    ]
    created = json.loads(calls[2][2])
    assert created["username"] == "sam@x.example" and created["requiredActions"] == ["UPDATE_PASSWORD"]
    assert calls[4][2] == b'"new-id"'
    assert "lifespan=259200" in calls[5][1] and json.loads(calls[5][2]) == ["UPDATE_PASSWORD"]
