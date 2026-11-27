# 0004. Service structure: a modular core API, with the AI components as separate services

- **Status:** Accepted
- **Date:** 2026-11-26

## Context

SupplySense has many business areas (companies and users, partners, catalogue, purchasing, sales,
disputes, collections, notifications) and several AI components (document reader, assistant, agents).
We must decide how these are packaged and deployed.

The expected scale at launch is small: tens of companies, mostly small and mid-size, and one development team.
Running and building cost matters more than independent deployment of every area.

Example: Priya at Ember Roasters creates an invoice for Corner Cup Cafes. Before saving, the system checks that
Priya belongs to Ember and may issue invoices, and that Corner Cup is one of Ember's customers.

## Options considered

| | A. Modular core API + separate AI services | B. Microservices for every area |
| --- | --- | --- |
| What runs | One core API (all business areas as modules) and 3 AI services | About 12 services, each with its own database |
| Priya's invoice check | Method calls inside one program, one database transaction | Network calls to the company and partner services |
| If one area is down | The core API is up or down as a whole | Other areas keep working (if built for it) |
| Saving across areas | One transaction: all saved or nothing | Events and compensating steps across databases |
| Containers, pipelines, dashboards | About 4 | About 12 |
| Cloud cost at small scale | Low | Several times higher for the same traffic |
| Build effort | Lower: one codebase pattern | Higher: networking, retries, tokens, consistency for every call |
| Scaling | Core API scales as one; AI services scale on their own | Every area scales on its own |
| Fits best | One team, early product, modest traffic | Many teams, very high or uneven traffic |

## Decision

Option A.

- **Core API** (`services/core-api`): one FastAPI application containing every business area as a module.
- **Separate AI services**: `document-reader`, `assistant` and `agents`. They are split out because their load and
  resources differ from the core API (slow, heavy, LLM-bound), so they must scale and fail on their own.
  The LLM router and guardrails are a shared library used by these services.
- **Microservices for business areas are the future plan**, triggered by real need (see below), not built up front.

### Rules that keep modules separable

1. **Each module owns its data.** Its tables live in its own PostgreSQL schema (for example `companies`, `sales`).
   No module reads or writes another module's tables, and there are no foreign keys or joins across module schemas;
   modules store each other's IDs instead. (This is a schema per business area, not the schema per company rejected in ADR 0003.)
2. **Modules talk only through a public interface.** Each module exposes a small `public` interface
   (for example `companies.public.get_membership(...)`). Other modules never import its repositories or models.
   An automated import check in the test suite fails the build if this rule is broken.
3. **Side effects travel as events.** A module announces what happened (for example `invoice.issued`) through an
   outbox table and an internal event bus. Other modules react to the event instead of being called directly.
4. **Same layers in every module:** API (endpoints), schemas, services (business rules), repositories, models.
5. **Shared code is small and generic:** token verification, the company-in-URL check, setting the row-level-security
   company for the request, logging and metrics. It contains no business rules.
6. **Row-level security applies inside every module schema**, as decided in ADR 0003.

### When a module becomes its own microservice

A module is extracted only when at least one of these is true and can be shown with data:

- it needs to scale very differently from the rest (for example month-end invoice volume),
- it needs different resources or libraries (for example GPU or heavy ML libraries),
- its failures or slowness are hurting other modules,
- a separate team needs to own and release it on its own schedule,
- compliance requires it to be isolated (for example payment card data).

Extraction then means: move the module's schema to its own database, replace the public interface with an HTTP client,
and move its events from the internal bus to Redis Streams or a message broker. The module's code stays the same.

## Consequences

- Faster to build and cheaper to run: one deployment for all business logic, one connection pool, fewer dashboards.
- Saves that span areas (an invoice and the customer's balance) can use a single database transaction.
- The core API is one unit of failure: a bad release affects every business area. Mitigated by health checks,
  rolling deployments and running more than one copy in Kubernetes.
- The core API scales as a whole, even if only one area is busy. Acceptable at the expected scale.
- The module rules must be enforced from the start (import check, schema per module, outbox events);
  otherwise the future split stops being possible.
- Calls between services still exist and are demonstrated: browser to gateway, gateway to core API and AI services,
  and AI services to the core API, each with short-lived tokens (ADR 0001).
