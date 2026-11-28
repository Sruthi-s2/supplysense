# gateway

The web app's single front door (backend-for-frontend, [ADR 0001](../../docs/decisions/0001-identity-keycloak-session-jwt.md)).
The browser holds only an HttpOnly session cookie; tokens stay in Redis on the server.

```
Browser ──cookie──▶ gateway ──Bearer token──▶ core-api
                       │
                       ├── web      (the React app's files)
                       ├── Keycloak (login, token exchange, refresh)
                       └── Redis    (sessions)
```

| Path | What it does |
| --- | --- |
| `GET /auth/login?next=/path` | Sends the browser to Keycloak's login page (authorization code flow with PKCE) |
| `GET /auth/callback` | Keycloak sends the browser back here; the code is exchanged for tokens, a session cookie is set |
| `GET /auth/session` | `{"authenticated": true/false}` |
| `POST /auth/logout` | Ends the session; returns Keycloak's logout address for the browser to open |
| `/api/...` | Forwarded to the core API with the session's access token, refreshed automatically before it expires |
| everything else | The web app (React), fetched from the `web` container, so pages, `/auth` and `/api` share one address |

## Protections

| Threat | Protection |
| --- | --- |
| Stolen login code | PKCE: only the gateway knows the verifier needed to use the code |
| Forged or replayed login callback | Random `state`, stored in Redis and usable once; `nonce` checked in the ID token |
| Token stolen by injected JavaScript (XSS) | Tokens never reach the browser; the cookie is HttpOnly |
| Another site acting as the user (CSRF) | SameSite=Lax cookie, and changes accepted only from our own origin |
| Redirect to a malicious site after login | `next` must be a path on our own site |

## Run the tests

From `services/gateway`, in the `supplysense` conda environment (no Keycloak or Redis needed):

```bash
pip install -r requirements-dev.txt
python -m pytest
```
