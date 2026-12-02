"""Calls to the core API on behalf of the signed-in person.

The agents have no access to the business database and no token of its own (ADR 0004): it forwards the person's access token,
so the core API's roles and row-level security apply exactly as if the person clicked through the web app.
"""

from __future__ import annotations

import httpx2


class CoreApiError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


class CoreApi:
    def __init__(self, http: httpx2.Client, base_url: str, token: str, company: str, agent: bool = False):
        """token: the person's access token, or (agent=True) the agents' shared secret for a scheduled workflow,
        which the core API turns into a read-only member of this company."""
        self.http = http
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.company = company
        self.headers = {"X-Agent-Token": token} if agent else {"Authorization": f"Bearer {token}"}

    def get(self, path: str, params: dict | None = None):
        return self._call("GET", path, params=params)

    def post(self, path: str, body: dict | None = None):
        return self._call("POST", path, body=body)

    def _call(self, method: str, path: str, params: dict | None = None, body: dict | None = None):
        try:
            response = self.http.request(
                method,
                f"{self.base_url}/companies/{self.company}{path}",
                params={k: v for k, v in (params or {}).items() if v not in (None, "")},
                json=body,
                headers=self.headers,
                timeout=15,
            )
        except httpx2.HTTPError as error:
            raise CoreApiError(502, "Core API not reachable") from error
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail", response.text)
            except ValueError:
                detail = response.text
            raise CoreApiError(response.status_code, str(detail))
        return response.json()
