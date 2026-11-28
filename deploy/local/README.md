# Local infrastructure

Starts the shared infrastructure and the SupplySense services on a developer machine.

| Service | What it does | Address |
| --- | --- | --- |
| PostgreSQL 16 + pgvector | Main database (business data, embeddings, audit) | `localhost:5432` |
| Redis 7 | Cache, sessions, rate limits, event stream | `localhost:6379` |
| Keycloak 26.8 | Login and organizations (OAuth 2.0 / OpenID Connect), SupplySense realm built in | http://localhost:8080 |
| Mailpit | Catches all outgoing email | http://localhost:8025 |
| gateway | Web front door: login, session cookie, forwarding to the core API and the web app | http://localhost:8000 |
| web | The React web app (served through the gateway) | - |
| core-api-migrate | Applies the core API's database migrations, then exits | - |
| core-api | SupplySense core API (all business modules) | http://localhost:8001 (docs at `/docs`) |

## First run

```bash
cd deploy/local
cp .env.example .env        # then edit the passwords in .env
docker compose up -d --build
docker compose ps           # every service should be "running" or "healthy"
```

Keycloak takes about a minute the first time. Then open http://localhost:8080 and sign in with
`KEYCLOAK_ADMIN` / `KEYCLOAK_ADMIN_PASSWORD` from your `.env`.

## Everyday commands

```bash
docker compose up -d --build   # start (rebuilds our images if they changed)
docker compose logs -f keycloak   # follow one service's logs
docker compose down         # stop (data is kept)
docker compose down -v      # stop and delete all local data
```

## Check the database

```bash
docker compose exec postgres psql -U supplysense -d supplysense -c "\dx"
```

The output should list the `vector` extension.

## Core API database accounts

The first time the database volume is created, `postgres/init/02-core-api-roles.sh` creates two accounts:

| Account | Used by | Can do |
| --- | --- | --- |
| `core_owner` | `core-api-migrate` (Alembic) | Create schemas and tables, change them |
| `core_app` | `core-api` (the running API) | Read and write rows only; cannot change tables or bypass row-level security |

On every `docker compose up`, `core-api-migrate` applies any new migrations and exits; `core-api` starts only
after it succeeds. Check the module schemas:

```bash
docker compose exec postgres psql -U supplysense -d supplysense -c "\dn+"
```

PostgreSQL runs the `init/` scripts only when its volume is new. After adding or changing a script,
reset with `docker compose down -v`, start again, and re-run `scripts/dev/seed_keycloak.py`.

## Keycloak realm

The `supplysense` realm is defined in `keycloak/realm/supplysense-realm.json` and imported automatically on startup.
Keycloak skips the import if the realm already exists, so after changing the file run
`docker compose down -v` and `docker compose up -d --build` to start fresh.

Admin console for the realm: http://localhost:8080/admin/master/console/#/supplysense
