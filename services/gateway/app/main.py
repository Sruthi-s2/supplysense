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
    /voice/ws       a live voice call (WebSocket): login cookie and page origin checked, then audio and events are
                    relayed to the voice service with the person's token, which the gateway keeps fresh
    /health         liveness check
    everything else the web app (React), fetched from the web container

The browser never sees a token: it only holds an HttpOnly session cookie.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import secrets
import time
from collections.abc import Awaitable, Callable
from urllib.parse import urlencode

import httpx2
from fastapi import FastAPI, Request, Response, WebSocket
from fastapi.responses import JSONResponse, RedirectResponse
from prometheus_client import Counter
from redis import Redis
from starlette.concurrency import run_in_threadpool
from starlette.websockets import WebSocketDisconnect

from app.config import Settings, settings as default_settings
from app.metrics import instrument
from app.oidc import Keycloak, LoginFailed, new_pkce_pair
from app.sessions import SessionStore

log = logging.getLogger("gateway")
VOICE_CALLS = Counter("gateway_voice_calls_total", "Voice calls through the gateway", ["outcome"])
COMPANY = re.compile(r"[a-z0-9][a-z0-9-]{0,99}")
THREAD = re.compile(r"[A-Za-z0-9-]{1,36}")
BROWSER_EVENTS = {"speech_start", "speech_end", "hangup"}  # all a browser may send besides audio
MAX_AUDIO_FRAME = 32_000   # 1 s of 16 kHz 16-bit audio
MAX_EVENT_CHARS = 256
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


async def connect_voice(url: str, headers: dict):
    """Open the WebSocket to the voice service (inside the Docker network: no proxy)."""
    from websockets.asyncio.client import connect

    return await connect(url, additional_headers=headers, proxy=None, open_timeout=10, max_size=2**22)


def create_app(settings: Settings, redis: Redis, http: httpx2.Client, keycloak: Keycloak | None = None,
               voice_connect: Callable[[str, dict], Awaitable] = connect_voice) -> FastAPI:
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

    def fresh_session(sid: str | None, margin: int = REFRESH_MARGIN_SECONDS) -> tuple[dict | None, str | None]:
        """The signed-in session with an access token valid for at least `margin` seconds, or (None, reason)."""
        session = sessions.get(sid)
        if session is None:
            return None, "Not signed in"
        if session["access_expires_at"] - time.time() < margin:
            try:
                session = sessions.update_tokens(sid, session, keycloak.refresh(session["refresh_token"]))
            except LoginFailed:
                sessions.delete(sid)  # Keycloak ended the session (logout elsewhere, idle timeout, disabled user)
                return None, "Session expired; please sign in again"
        return session, None

    def forward_blocking(base_url: str, path: str, request: Request, body: bytes, timeout: int) -> Response:
        if request.method not in SAFE_METHODS and not origin_allowed(request):
            return JSONResponse({"detail": "Request not from SupplySense"}, status_code=403)
        session, problem = fresh_session(session_id(request))
        if session is None:
            return JSONResponse({"detail": problem}, status_code=401)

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

    # Live voice calls ---------------------------------------------------------
    @app.websocket("/voice/ws")
    async def voice_call(ws: WebSocket, company: str = "", thread_id: str | None = None):
        """A browser call. Checks, in order: the page's origin (WebSockets skip the browser's same-origin rules, so a
        foreign page could otherwise open a call with the person's cookie), valid parameters, a signed-in session,
        and at most one call per session at a time. Then everything is relayed to the voice service."""
        if ws.headers.get("origin") not in settings.allowed_origins:
            VOICE_CALLS.labels("bad_origin").inc()
            await ws.close(code=1008)  # before accept: refused with HTTP 403
            return
        if not COMPANY.fullmatch(company) or (thread_id is not None and not THREAD.fullmatch(thread_id)):
            await ws.close(code=1008)
            return
        sid = ws.cookies.get(settings.cookie_name)
        session, _ = await run_in_threadpool(fresh_session, sid, settings.voice_check_seconds * 2)
        if session is None:
            VOICE_CALLS.labels("not_signed_in").inc()
            await ws.close(code=1008)
            return
        lock = f"voice-call:{hashlib.sha256(sid.encode()).hexdigest()[:32]}"
        if not await run_in_threadpool(redis.set, lock, "1", nx=True, ex=settings.voice_check_seconds * 4):
            VOICE_CALLS.labels("busy").inc()
            await ws.accept()
            await ws.send_json({"type": "error", "status": 409, "message": "You already have a call open."})
            await ws.close(code=1008)
            return
        await ws.accept()
        params = {"company": company, **({"thread_id": thread_id} if thread_id else {})}
        try:
            upstream = await voice_connect(f"{settings.voice_url}/v1/session?{urlencode(params)}",
                                           {"X-Internal-Token": settings.voice_internal_token,
                                            "Authorization": f"Bearer {session['access_token']}"})
        except Exception:
            VOICE_CALLS.labels("voice_unreachable").inc()
            await run_in_threadpool(redis.delete, lock)
            await ws.send_json({"type": "error", "status": 502, "message": "Voice is not available right now."})
            await ws.close(code=1011)
            return

        VOICE_CALLS.labels("started").inc()
        started = time.monotonic()

        async def browser_to_voice():
            while True:
                message = await ws.receive()
                if message["type"] == "websocket.disconnect":
                    return
                if message.get("bytes") is not None:
                    if len(message["bytes"]) <= MAX_AUDIO_FRAME:
                        await upstream.send(message["bytes"])
                    continue
                text = message.get("text") or ""
                try:
                    event = json.loads(text) if len(text) <= MAX_EVENT_CHARS else None
                except ValueError:
                    event = None
                # Only VAD and call-screen events pass, rebuilt from scratch: a browser can never send "auth"
                # (a token) or anything else to the voice service.
                if isinstance(event, dict) and event.get("type") in BROWSER_EVENTS:
                    await upstream.send(json.dumps({"type": event["type"]}))
                    if event["type"] == "hangup":
                        return

        async def voice_to_browser():
            async for message in upstream:
                if isinstance(message, bytes):
                    await ws.send_bytes(message)
                else:
                    await ws.send_text(message)

        async def keep_alive():
            """Every few seconds: is the person still signed in (logout ends the call)? Refresh the token before it
            runs out and hand the new one to the voice service; keep the one-call lock; enforce the maximum length."""
            while True:
                await asyncio.sleep(settings.voice_check_seconds)
                if time.monotonic() - started > settings.voice_max_call_seconds:
                    await ws.send_json({"type": "error", "status": 408, "message": "The call reached its time limit."})
                    return
                current, _ = await run_in_threadpool(fresh_session, sid, settings.voice_check_seconds * 2)
                if current is None:
                    await ws.send_json({"type": "error", "status": 401, "message": "Signed out: the call has ended."})
                    return
                await upstream.send(json.dumps({"type": "auth", "access_token": current["access_token"]}))
                await run_in_threadpool(redis.expire, lock, settings.voice_check_seconds * 4)

        tasks = [asyncio.create_task(job()) for job in (browser_to_voice, voice_to_browser, keep_alive)]
        try:
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
            for task in done:
                if task.exception() and not isinstance(task.exception(), WebSocketDisconnect):
                    log.warning("voice call relay stopped: %s", type(task.exception()).__name__)
        finally:
            VOICE_CALLS.labels("ended").inc()
            await run_in_threadpool(redis.delete, lock)
            for close in (upstream.close(), ws.close()):
                try:
                    await close
                except Exception:
                    pass  # already closed by the other side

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
