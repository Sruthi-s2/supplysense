"""SupplySense gateway: the web app's single front door (backend-for-frontend, ADR 0001, ADR 0004).

    /auth/login     send the browser to Keycloak's login page
    /auth/callback  Keycloak sends the browser back here; tokens are stored server-side, a session cookie is set
    /auth/session   is this browser signed in?
    /auth/logout    end the session here and in Keycloak
    /auth/demo-account  the read-only demo company's sign-in, shown on the landing page (if turned on)
    /public/demo-requests  the landing page's "Request a demo" form, forwarded to the core API without a token
    /api/...        forwarded to the core API with the session's access token (refreshed when it expires)
    /agents/...     forwarded to the AI agents the same way (they call the core API with that same token)
    /partner-api/.. a partner's own system, with its API key (no session, no cookie): rate-limited per key,
                    forwarded to the core API, which checks the key
    /health         liveness check
    everything else the web app (React), fetched from the web container

The browser never sees a token: it only holds an HttpOnly session cookie.
"""

from __future__ import annotations

import hashlib
import re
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

LOGIN_HINT = re.compile(r"[A-Za-z0-9._@-]{1,100}")  # a username or email; nothing else is passed on to Keycloak
REFRESH_MARGIN_SECONDS = 30  # refresh the access token when it has less than this left
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
FORWARDED_REQUEST_HEADERS = {"accept", "content-type", "accept-language"}
FORWARDED_RESPONSE_HEADERS = {"content-type", "cache-control"}
PARTNER_REQUEST_HEADERS = {"accept", "content-type", "x-api-key", "idempotency-key"}
PARTNER_RESPONSE_HEADERS = {"content-type", "idempotent-replayed", "www-authenticate"}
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
    def login(next: str | None = None, login_hint: str | None = None):
        state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        verifier, challenge = new_pkce_pair()
        sessions.save_login(state, {"nonce": nonce, "verifier": verifier, "next": safe_next(next)})
        hint = login_hint if login_hint and LOGIN_HINT.fullmatch(login_hint) else None
        return RedirectResponse(keycloak.login_redirect(state, nonce, challenge, hint), status_code=302)

    @app.get("/auth/demo-account")
    def demo_account():
        """The live demo: a read-only (viewer) account of a demo company. Shown to visitors on purpose."""
        if not settings.demo_password:
            return {"available": False}
        return {"available": True, "username": settings.demo_username, "password": settings.demo_password}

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

    # The public "Request a demo" form ---------------------------------------
    @app.post("/public/demo-requests")
    async def demo_request(request: Request):
        body = await request.body()
        return await run_in_threadpool(demo_request_blocking, request, body)

    def demo_request_blocking(request: Request, body: bytes) -> Response:
        if not origin_allowed(request):
            return JSONResponse({"detail": "Request not from SupplySense"}, status_code=403)
        visitor = request.client.host if request.client else "unknown"
        key = f"demo-requests:{visitor}"
        count = redis.incr(key)
        if count == 1:
            redis.expire(key, 3600)
        if count > settings.demo_requests_per_hour:
            return JSONResponse({"detail": "Too many requests from here; please try again later"}, status_code=429)
        try:
            upstream = http.post(f"{settings.core_api_url}/public/demo-requests", content=body,
                                 headers={"content-type": "application/json"}, timeout=15)
        except httpx2.HTTPError:
            return JSONResponse({"detail": "Service not reachable"}, status_code=502)
        return Response(content=upstream.content, status_code=upstream.status_code,
                        headers={k: v for k, v in upstream.headers.items() if k.lower() in FORWARDED_RESPONSE_HEADERS})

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

    # The partner API: a partner's own system, not a browser -------------------
    @app.api_route("/partner-api/{path:path}", methods=["GET", "POST"])
    async def partner_api(path: str, request: Request):
        body = await request.body()
        return await run_in_threadpool(partner_api_blocking, path, request, body)

    def partner_api_blocking(path: str, request: Request, body: bytes) -> Response:
        api_key = request.headers.get("x-api-key")
        if not api_key:
            return JSONResponse({"detail": "Send your SupplySense API key in the X-API-Key header"}, status_code=401,
                                headers={"WWW-Authenticate": "ApiKey"})
        # Count per key (its hash, never the key itself) per minute; the core API checks whether the key is valid.
        key = f"partner-api:{hashlib.sha256(api_key.encode()).hexdigest()[:32]}:{int(time.time() // 60)}"
        count = redis.incr(key)
        if count == 1:
            redis.expire(key, 120)
        if count > settings.partner_api_per_minute:
            return JSONResponse({"detail": "Too many calls with this key; try again in a minute"}, status_code=429,
                                headers={"Retry-After": "60"})
        headers = {k: v for k, v in request.headers.items() if k.lower() in PARTNER_REQUEST_HEADERS}
        try:
            upstream = http.request(request.method, f"{settings.core_api_url}/partner-api/{path}",
                                    params=list(request.query_params.multi_items()), content=body,
                                    headers=headers, timeout=30)
        except httpx2.HTTPError:
            return JSONResponse({"detail": "Service not reachable"}, status_code=502)
        return Response(content=upstream.content, status_code=upstream.status_code,
                        headers={k: v for k, v in upstream.headers.items() if k.lower() in PARTNER_RESPONSE_HEADERS})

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
