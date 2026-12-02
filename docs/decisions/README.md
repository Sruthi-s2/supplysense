# Architecture decision records (ADRs)

An ADR records one important design decision: the context, the options considered, the choice and its consequences.
ADRs are never rewritten. If a decision changes, a new ADR replaces the old one and the old one is marked "Superseded".

| ADR | Title | Status |
| --- | --- | --- |
| [0001](0001-identity-keycloak-session-jwt.md) | Identity: Keycloak, session cookie in the browser, short-lived JWTs inside | Accepted |
| [0002](0002-postgresql-main-database.md) | PostgreSQL (with pgvector) as the main database | Accepted |
| [0003](0003-multi-tenancy-model.md) | Multi-tenancy: Keycloak Organizations and shared tables with row-level security | Accepted |
| [0004](0004-modular-monolith-with-separate-ai-services.md) | Service structure: a modular core API, with the AI components as separate services | Accepted |
| [0005](0005-agent-orchestration-langgraph.md) | Agent orchestration: a LangGraph supervisor with specialist agents and human approval | Accepted |
| [0006](0006-observability-prometheus-grafana.md) | Observability: Prometheus metrics, a Grafana dashboard, and audit log lines | Accepted |
| [0007](0007-no-self-sign-up-onboarding.md) | No self sign-up: demo requests, onboarding by a platform admin, a read-only live demo | Accepted |

To add a decision, copy `template.md` to the next number.
