# core-api

One FastAPI application containing every business area as a module ([ADR 0004](../../docs/decisions/0004-modular-monolith-with-separate-ai-services.md)).

```
app/
  main.py        creates the app and plugs in the routers
  config.py      settings from environment variables (prefix CORE_API_)
  shared/        generic code used by every module (health check now; tokens, tenant context, database later)
  modules/       business modules, added one at a time
tests/
```

## Run with the local stack

From `deploy/local`:

```bash
docker compose up -d --build core-api
curl http://localhost:8001/health
```

Interactive API docs: http://localhost:8001/docs

## Run the tests

From `services/core-api`, in the `supplysense` conda environment:

```bash
pip install -r requirements-dev.txt
python -m pytest
```
