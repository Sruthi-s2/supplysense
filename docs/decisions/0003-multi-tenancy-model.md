# 0003. Multi-tenancy: Keycloak Organizations and shared tables with row-level security

- **Status:** Accepted
- **Date:** 2026-11-26

## Context

SupplySense serves many companies (tenants), mostly small and mid-size businesses. Two layers must
separate them:

1. **Identity:** who a user is and which companies they belong to (Keycloak).
2. **Business data:** each company's orders, invoices, payments and disputes (PostgreSQL).

Example used throughout this record:

- **Ember Roasters:** Priya (owner), Leo (accounts receivable)
- **Corner Cup Cafés:** Maya (accounts payable)
- **Dana:** a freelance accountant working for both: accounts receivable at Ember, accounts payable at Corner Cup

## Options considered

### Identity layer

| | A. One realm per company | B. One realm, companies as Keycloak Organizations |
| --- | --- | --- |
| Isolation | Strongest: nothing shared | Strong: users see only organizations they belong to |
| New company | Create and configure a whole realm | Add one organization |
| Security setting change | Repeat in every realm | Change once |
| Dana | Two accounts, two passwords | One account, chooses the company after login |
| Token carries the company | Through the issuing realm | As a field (organization) inside the token |

### Data layer

| | Shared tables (`company_id` on every row) | Schema per company | Database per company |
| --- | --- | --- | --- |
| Isolation | Good, enforced by row-level security | Better | Strongest |
| Schema changes | Once | Repeated per company | Repeated per company |
| Platform analytics and ML across companies | One query | Combine many schemas | Combine many databases |
| Operating cost | Lowest | Medium | Highest |

## Decision

- **Identity:** option B. One `supplysense` realm with Keycloak Organizations. Keycloak answers *who the user is*
  and *which companies they belong to*.
- **Roles per company** live in the SupplySense database (a membership table: user, company, role), because a user's
  role can differ by company (Dana).
- **Data:** shared tables. Every business table has a `company_id` column, and PostgreSQL row-level security
  filters every query to the company in the current request.

The design is deliberately sized for many small and mid-size customers. It is upgraded only when a real need appears.

## Risks and mitigations

| Risk | Mitigation |
| --- | --- |
| A developer or a bug bypasses the row filter | The application connects as a restricted database role without permission to bypass row-level security; `FORCE ROW LEVEL SECURITY` applies the policy even to table owners; only migrations use an admin role |
| A query forgets the company filter | The company is set per request from the verified token (`SET LOCAL`), and the database applies the filter automatically |
| An AI agent generates an unsafe query | The agent's queries run under the same restricted role and company context, so row-level security still applies |
| Isolation silently breaks after a change | Automated tests in every build attempt cross-company reads and must return zero rows |
| One table grows very large | Indexes on `company_id`; table partitioning by company; sharding by `company_id` (for example Citus) if needed |
| Cross-company ML uses another company's data | Allowed only under the terms of service, using anonymised features; no company's details are shown to another |

## Upgrade path

- A customer that legally requires physical separation, data residency, or its own backup gets a **dedicated database**
  (hybrid model), without changing the identity layer.
- A customer that requires fully separate login settings can get **its own realm**.

## Consequences

- Adding a company is a data operation, not an infrastructure task.
- One schema to migrate, back up and monitor.
- Platform-wide reporting, analytics and model training are simple.
- Isolation depends on database configuration and tests being correct, so both are treated as critical.
