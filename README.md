# SupplySense

An AI-native platform for buying, selling and getting paid. Any business can sign up and run its
order-to-cash (selling) and procure-to-pay (buying) processes in one place, as a buyer, a seller, or both.

> Status: early development. This repository is built module by module; see `docs/weekly-log.md`.

## What it does

- **Purchasing (procure-to-pay):** purchase orders, goods receipt, supplier invoices, matching, paying bills.
- **Sales (order-to-cash):** sales orders, shipping, invoices, incoming payments, collections.
- **Disputes:** catch purchase order / delivery / invoice mismatches early and settle them between both sides.
- **Planning:** cash and stock forecasts.
- **AI on every screen:** an assistant that answers only from the company's own data and never acts without approval.

Partners who do not use SupplySense still take part through email and a time-limited guest link.

## Architecture goals

- Multi-tenant: many companies on one platform, each company's data isolated.
- Secure by design: Keycloak (OAuth 2.0 / OpenID Connect), session cookies in the browser,
  short-lived scoped tokens between services and for AI agents.
- Event-driven services, per-tenant rate limits, caching, horizontal scaling.
- AI platform: document reading, ML predictions, retrieval-augmented assistant, agent orchestration with
  human approval, a router that switches between local and cloud LLMs.
- Observable and deployable: metrics, traces, LLM tracing, CI/CD, Docker, Kubernetes, AWS.

## Repository layout (planned)

```
apps/web/      React frontend
services/      FastAPI services
ai/            ML models, document reader, assistant, LLM router, agents
pipelines/     data preparation and training pipelines
data/          download scripts only (datasets are not committed)
deploy/        Docker, Kubernetes, Terraform
tests/         unit, integration and load tests
docs/          requirements, architecture decisions, weekly log
```

## Getting started

Local setup instructions will be added with the first runnable module.
