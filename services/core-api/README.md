# core-api

One FastAPI application containing every business area as a module ([ADR 0004](../../docs/decisions/0004-modular-monolith-with-separate-ai-services.md)).

```
app/
  main.py        creates the app and plugs in the routers
  config.py      settings from environment variables (prefix CORE_API_)
  shared/        generic code used by every module: health checks, database connection (tokens and tenant context later)
  modules/       business modules, added one at a time
migrations/      Alembic: numbered database changes (versions/0001_..., 0002_...)
tests/
```

## Run with the local stack

From `deploy/local`:

```bash
docker compose up -d --build core-api
curl http://localhost:8001/health
```

Interactive API docs: http://localhost:8001/docs

| Endpoint | Meaning |
| --- | --- |
| `/health` | Liveness: the process is up |
| `/ready` | Readiness: the API can reach the database (503 if not) |

## Database migrations

Migrations run as `core_owner`; the API itself runs as the restricted `core_app` account.
Docker Compose applies them automatically (`core-api-migrate`). To see the current version:

```bash
docker compose run --rm core-api-migrate alembic current
```

Each module's tables live in the module's own PostgreSQL schema (ADR 0004). Applied migrations are
recorded in the `core_migrations` schema.

The tables are described twice: in each module's `models.py` (used by the code) and in the migration files
(used to change the database). To confirm the two agree:

```bash
docker compose run --rm core-api-migrate alembic check
```

"No new upgrade operations detected" means they match.

## Modules

| Module | Schema | Tables |
| --- | --- | --- |
| companies | `companies` | `companies`, `users`, `memberships`, `role_settings` |

## Run the tests

From `services/core-api`, in the `supplysense` conda environment:

```bash
pip install -r requirements-dev.txt
python -m pytest
```

Tests in `tests/db/` talk to the local PostgreSQL as the restricted `core_app` account (password taken from
`deploy/local/.env`). Start the local stack first; without it these tests are skipped, not failed.
Each test runs in a transaction that is rolled back, so the demo data is never changed.

## Row-level security

Each request tells the database who it is for, for that transaction only (`app/shared/tenancy.py`):
`app.company_id` (the chosen company) and `app.user_id` (the signed-in person). Policies in migration `0003`
then filter every query, even one without a `WHERE` clause. With no context set, nothing is visible.
