"""SupplySense gateway: the web app's single front door (backend-for-frontend, ADR 0001, ADR 0004).

    /auth/login     send the browser to Keycloak's login page
    /auth/callback  Keycloak sends the browser back here; tokens are stored server-side, a session cookie is set
    /auth/session   is this browser signed in?
    /auth/logout    end the session here and in Keycloak
    /api/...        forwarded to the core API with the session's access token (refreshed when it expires)
    /agents/...     forwarded to the AI agents the same way (they call the core API with that same token)
    /health         liveness check
    everything else the web app (React), fetched from the web container

The browser never sees a token: it only holds an HttpOnly session cookie.
"""

from __future__ import annotations

import secrets
import time

import httpx2
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from redis import Redis
from starlette.concurrency import run_in_threadpool

from app.config import Settings, settings as default_settings
from app.metrics import instrument
from app.oidc import Keycloak, LoginFailed, new_pkce_pair
from app.sessions import SessionStore

REFRESH_MARGIN_SECONDS = 30  # refresh the access token when it has less than this left
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
FORWARDED_REQUEST_HEADERS = {"accept", "content-type", "accept-language"}
FORWARDED_RESPONSE_HEADERS = {"content-type", "cache-control"}
WEB_RESPONSE_HEADERS = {
    "content-type", "cache-control", "etag", "last-modified",
    "content-security-policy", "x-content-type-options", "referrer-policy",
}


def create_app(settings: Settings, redis: Redis, http: httpx2.Client, keycloak: Keycloak | None = None) -> FastAPI:
    app = FastAPI(title="SupplySense gateway", docs_url=None, redoc_url=None)
    instrument(app, "gateway", internal_only=True)
    sessions = SessionStore(redis, settings.session_idle_seconds, settings.session_max_seconds)
    keycloak = keycloak or Keycloak(settings, http)

    def session_id(request: Request) -> str | None:
        return request.cookies.get(settings.cookie_name)

    def safe_next(target: str | None) -> str:
        """Only paths on our own site, never "//evil.example" or "https://evil.example" (open redirect)."""
        if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
            return target
        return "/"

    def origin_allowed(request: Request) -> bool:
        """CSRF protection: changes are accepted only from our own pages."""
        origin = request.headers.get("origin")
        if origin is None:
            referer = request.headers.get("referer", "")
            origin = "/".join(referer.split("/")[:3]) if referer else None
        return origin in settings.allowed_origins

    @app.get("/health")
    def health():
        return {"status": "ok", "service": "gateway"}

    # Login ---------------------------------------------------------------
    @app.get("/auth/login")
    def login(next: str | None = None):
        state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        verifier, challenge = new_pkce_pair()
        sessions.save_login(state, {"nonce": nonce, "verifier": verifier, "next": safe_next(next)})
        return RedirectResponse(keycloak.login_redirect(state, nonce, challenge), status_code=302)

    @app.get("/auth/callback")
    def callback(state: str | None = None, code: str | None = None, error: str | None = None):
        if error:
            return JSONResponse({"detail": f"Login was not completed: {error}"}, status_code=400)
        login_data = sessions.take_login(state) if state else None
        if not login_data or not code:
            return JSONResponse({"detail": "Unknown or expired login; please start again"}, status_code=400)
        try:
            tokens = keycloak.exchange_code(code, login_data["verifier"])
            keycloak.verify_id_token(tokens["id_token"], login_data["nonce"])
        except (LoginFailed, KeyError) as failure:
            return JSONResponse({"detail": f"Login failed: {failure}"}, status_code=400)

        response = RedirectResponse(settings.web_app_url + login_data["next"], status_code=302)
        response.set_cookie(
            settings.cookie_name,
            sessions.create(tokens),
            max_age=settings.session_max_seconds,
            httponly=True,                 # JavaScript cannot read it (protects against XSS stealing it)
            secure=settings.cookie_secure, # HTTPS only in the cloud
            samesite="lax",                # not sent on cross-site form posts (helps against CSRF)
            path="/",
        )
        return response

    @app.get("/auth/session")
    def session_status(request: Request):
        return {"authenticated": sessions.get(session_id(request)) is not None}

    @app.post("/auth/logout")
    def logout(request: Request):
        if not origin_allowed(request):
            return JSONResponse({"detail": "Request not from SupplySense"}, status_code=403)
        sid = session_id(request)
        session = sessions.get(sid)
        if sid:
            sessions.delete(sid)
        response = JSONResponse({"logout_url": keycloak.logout_redirect(session and session.get("id_token"))})
        response.delete_cookie(settings.cookie_name, path="/")
        return response

    # Forwarding to the core API ------------------------------------------
    @app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    async def forward(path: str, request: Request):
        body = await request.body()
        # Redis and the HTTP client are blocking, so the work runs in a worker thread, keeping the server responsive.
        return await run_in_threadpool(forward_blocking, settings.core_api_url, path, request, body, 30)

    @app.api_route("/agents/{path:path}", methods=["GET", "POST", "PUT"])
    async def forward_to_agents(path: str, request: Request):
        body = await request.body()
        # A local model can take a while to answer, so the timeout is longer than for the core API.
        return await run_in_threadpool(forward_blocking, settings.agents_url, path, request, body, 180)

    def forward_blocking(base_url: str, path: str, request: Request, body: bytes, timeout: int) -> Response:
        if request.method not in SAFE_METHODS and not origin_allowed(request):
            return JSONResponse({"detail": "Request not from SupplySense"}, status_code=403)
        sid = session_id(request)
        session = sessions.get(sid)
        if session is None:
            return JSONResponse({"detail": "Not signed in"}, status_code=401)

        if session["access_expires_at"] - time.time() < REFRESH_MARGIN_SECONDS:
            try:
                session = sessions.update_tokens(sid, session, keycloak.refresh(session["refresh_token"]))
            except LoginFailed:
                sessions.delete(sid)  # Keycloak ended the session (logout elsewhere, idle timeout, disabled user)
                return JSONResponse({"detail": "Session expired; please sign in again"}, status_code=401)

        headers = {k: v for k, v in request.headers.items() if k.lower() in FORWARDED_REQUEST_HEADERS}
        headers["Authorization"] = f"Bearer {session['access_token']}"
        try:
            upstream = http.request(
                request.method,
                f"{base_url}/{path}",
                params=list(request.query_params.multi_items()),
                content=body,
                headers=headers,
                timeout=timeout,
            )
        except httpx2.HTTPError:
            return JSONResponse({"detail": "Service not reachable"}, status_code=502)
        return Response(
            content=upstream.content,
            status_code=upstream.status_code,
            headers={k: v for k, v in upstream.headers.items() if k.lower() in FORWARDED_RESPONSE_HEADERS},
        )

    # The web app ----------------------------------------------------------
    # Registered last, so /auth, /api, /agents and /health are matched first. One address for the browser
    # (localhost:8000) means the session cookie and the pages always share the same origin.
    @app.get("/{path:path}")
    def web_app(path: str, request: Request):
        try:
            page = http.get(f"{settings.web_url}/{path}", params=list(request.query_params.multi_items()), timeout=10)
        except httpx2.HTTPError:
            return JSONResponse({"detail": "Web app not reachable"}, status_code=502)
        return Response(
            content=page.content,
            status_code=page.status_code,
            headers={k: v for k, v in page.headers.items() if k.lower() in WEB_RESPONSE_HEADERS},
        )

    return app


app = create_app(
    default_settings,
    Redis.from_url(default_settings.redis_url, decode_responses=True),
    httpx2.Client(),
)
