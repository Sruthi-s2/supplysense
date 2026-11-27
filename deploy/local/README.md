# Local infrastructure

Starts the shared infrastructure SupplySense needs on a developer machine.

| Service | What it does | Address |
| --- | --- | --- |
| PostgreSQL 16 + pgvector | Main database (business data, embeddings, audit) | `localhost:5432` |
| Redis 7 | Cache, sessions, rate limits, event stream | `localhost:6379` |
| Keycloak 26 | Login and roles (OAuth 2.0 / OpenID Connect) | http://localhost:8080 |
| Mailpit | Catches all outgoing email | http://localhost:8025 |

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
