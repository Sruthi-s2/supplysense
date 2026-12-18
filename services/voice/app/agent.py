"""Agent adapter: how a voice turn reaches the existing agents.

The voice service sends the recognised text to the same endpoint the chat panel uses (POST /runs on the agents service)
with the person's own access token, so the same supervisor, specialists, tools, approvals, roles and row-level security
apply. It also reads the company's partner names from the core API (with the same token): they go to Whisper as hints
and are used to correct misheard names (app.names).

Nothing here decides what the agents may do: the agents and the core API still check everything.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

import httpx2

from app.config import Settings, settings


class AgentError(Exception):
    """The agents or the core API could not answer. `spoken` is safe to say to the person."""

    def __init__(self, status: int, spoken: str):
        super().__init__(spoken)
        self.status = status
        self.spoken = spoken


@dataclass
class AgentReply:
    thread_id: str
    status: str                       # "done" or "waiting" (an action waits for approval)
    answer: str | None
    approval: dict | None = None
    raw: dict = field(default_factory=dict)


class AgentClient:
    def __init__(self, http: httpx2.Client, config: Settings) -> None:
        self.http = http
        self.config = config

    def partner_names(self, company: str, token: str) -> list[str]:
        """Active partner names of this company (only what the person may see). Empty if the core API fails:
        names are a help for recognition, a call must not break without them."""
        try:
            response = self.http.get(f"{self.config.core_api_url.rstrip('/')}/companies/{company}/partners",
                                     headers={"Authorization": f"Bearer {token}"}, timeout=10)
            response.raise_for_status()
            return [p["name"] for p in response.json() if p.get("status", "active") == "active"]
        except (httpx2.HTTPError, ValueError, KeyError, TypeError):
            return []

    def ask(self, company: str, token: str, message: str, thread_id: str | None) -> AgentReply:
        body = {"company": company, "message": message, "thread_id": thread_id}
        try:
            response = self.http.post(f"{self.config.agents_url.rstrip('/')}/runs", json=body,
                                      headers={"Authorization": f"Bearer {token}"},
                                      timeout=self.config.agent_timeout_seconds)
        except httpx2.TimeoutException as error:
            raise AgentError(504, "Sorry, that is taking too long. Please try again.") from error
        except httpx2.HTTPError as error:
            raise AgentError(502, "Sorry, I can't reach the assistant right now.") from error
        if response.status_code == 409:
            raise AgentError(409, "There is an action waiting for your approval on screen. "
                                  "Please approve or reject it first.")
        if response.status_code in (401, 403):
            raise AgentError(response.status_code, "Sorry, you are not allowed to do that here.")
        if response.status_code == 503:
            raise AgentError(503, "Sorry, the AI model is not available right now.")
        if response.status_code >= 400:
            raise AgentError(response.status_code, "Sorry, something went wrong. Please try again.")
        data = response.json()
        return AgentReply(thread_id=data["thread_id"], status=data["status"], answer=data.get("answer"),
                          approval=data.get("approval"), raw=data)


@lru_cache
def get_agent_client() -> AgentClient:
    """One HTTP connection pool for the whole process. Tests replace it with a fake."""
    return AgentClient(httpx2.Client(), settings)
