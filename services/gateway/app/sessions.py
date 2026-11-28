"""Server-side sessions in Redis. The browser only holds a random session id in an HttpOnly cookie;
the tokens themselves never reach the browser (backend-for-frontend pattern, ADR 0001)."""

from __future__ import annotations

import json
import secrets
import time

from redis import Redis

LOGIN_STATE_SECONDS = 600  # a started login must finish within 10 minutes


class SessionStore:
    def __init__(self, redis: Redis, idle_seconds: int, max_seconds: int):
        self.redis = redis
        self.idle_seconds = idle_seconds
        self.max_seconds = max_seconds

    # Login in progress (between the redirect to Keycloak and the callback) ------
    def save_login(self, state: str, data: dict) -> None:
        self.redis.setex(f"login:{state}", LOGIN_STATE_SECONDS, json.dumps(data))

    def take_login(self, state: str) -> dict | None:
        """Read and delete in one step, so a login callback can be used only once."""
        raw = self.redis.getdel(f"login:{state}")
        return json.loads(raw) if raw else None

    # Signed-in sessions ----------------------------------------------------
    def create(self, tokens: dict) -> str:
        session_id = secrets.token_urlsafe(32)
        now = int(time.time())
        self._write(session_id, {**self._from_tokens(tokens), "created_at": now})
        return session_id

    def get(self, session_id: str | None) -> dict | None:
        if not session_id:
            return None
        raw = self.redis.get(f"session:{session_id}")
        if not raw:
            return None
        session = json.loads(raw)
        if time.time() - session["created_at"] > self.max_seconds:
            self.delete(session_id)
            return None
        self.redis.expire(f"session:{session_id}", self.idle_seconds)  # sliding idle timeout
        return session

    def update_tokens(self, session_id: str, session: dict, tokens: dict) -> dict:
        session = {**session, **self._from_tokens(tokens, previous=session)}
        self._write(session_id, session)
        return session

    def delete(self, session_id: str) -> None:
        self.redis.delete(f"session:{session_id}")

    def _write(self, session_id: str, session: dict) -> None:
        self.redis.setex(f"session:{session_id}", self.idle_seconds, json.dumps(session))

    @staticmethod
    def _from_tokens(tokens: dict, previous: dict | None = None) -> dict:
        previous = previous or {}
        return {
            "access_token": tokens["access_token"],
            "access_expires_at": int(time.time()) + int(tokens.get("expires_in", 300)),
            "refresh_token": tokens.get("refresh_token", previous.get("refresh_token")),
            "id_token": tokens.get("id_token", previous.get("id_token")),
        }
