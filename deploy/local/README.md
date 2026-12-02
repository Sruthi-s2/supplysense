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
| ml-service | Internal ML models (payment-delay risk); only the core API reaches it | - |
| agents | AI agents (LangGraph supervisor + specialists); reached through the gateway at `/agents/...` | - |
| prometheus | Collects metrics from every service's `/metrics` | http://localhost:9090 |
| grafana | The "SupplySense · Operations & AI agents" dashboard (user `admin`, `GRAFANA_ADMIN_PASSWORD`) | http://localhost:3000 |

## First run

```bash
cd deploy/local
cp .env.example .env        # then edit the passwords in .env
docker compose up -d --build
docker compose ps           # every service should be "running" or "healthy"
```

Keycloak takes about a minute the first time. Then open http://localhost:8080 and sign in with
`KEYCLOAK_ADMIN` / `KEYCLOAK_ADMIN_PASSWORD` from your `.env`.

## AI agents

The agents (a supervisor with Collections, Payables, Procurement and Sales agents) use Qwen through Ollama on your
machine by default, not in Docker, so it can use the Mac's GPU.

```bash
ollama pull qwen2.5:7b     # once (about 4.7 GB); the 3B model is too weak for tool use
ollama list                # the name must match OLLAMA_MODEL in .env
```

The agents keep conversations in their own database `agents`. A new PostgreSQL volume creates it by itself. For an
existing volume, create it once (use the AGENTS_DB_PASSWORD from your .env):

```bash
docker compose exec postgres psql -U supplysense -d supplysense \
  -c "CREATE USER agents WITH PASSWORD 'your-agents-password'" -c "CREATE DATABASE agents OWNER agents"
```

A cloud model is used only after the platform admin offers it and the company owner opts in. Choose it with
`AGENTS_CLOUD_PROVIDER` (`bedrock`, `anthropic` or `openai`) and fill in what it needs: for Bedrock,
`BEDROCK_MODEL_ID` and an access key (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`) of an IAM user with Bedrock
access. If the cloud model fails, the agents fall back to the local model.

## Observability

Every service counts its requests, failures and response times per endpoint (`/metrics`, Prometheus format); the
agents also count runs, steps, approvals, actions, documents read and cloud→local fallbacks. Prometheus collects
them every 15 seconds; Grafana shows the **SupplySense · Operations & AI agents** dashboard (folder SupplySense). Logs: each service
writes one line per request, and the agents one audit line per run (who, model, steps; never the question):
`docker compose logs -f agents`. Metrics use endpoint patterns, never real URLs, so no company names leak into them.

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
