# Services

Backend services written in Python with FastAPI. The structure is decided in
[ADR 0004](../docs/decisions/0004-modular-monolith-with-separate-ai-services.md).

## core-api

One application containing every business area as a module. Each module owns its own database schema
and talks to other modules only through its public interface and events.

| Module | Responsibility |
| --- | --- |
| companies | Companies, users, memberships, roles and role settings, onboarding, partner invitations |
| partners | Customers, suppliers, payment terms, credit limits |
| catalogue | Products, prices, stock |
| purchasing | Purchase orders, goods receipt, supplier invoices, matching, bill payment (procure-to-pay) |
| sales | Sales orders, shipping, invoices, incoming payments (order-to-cash) |
| disputes | Mismatches raised and settled between buyer and seller |
| collections | Overdue invoices, reminders, follow-up plans |
| notifications | Emails and in-app notifications |

Every module uses the same layers: API (endpoints), schemas, services (business rules), repositories, models.

## Gateway

The web app's single entry point: browser session, routing to the core API and AI services, rate limiting.
Built together with the web app.

## AI services

Run as separate services because their load and resources differ from the core API. See [ai/](../ai/README.md).

Every request carries the company (tenant) identity, and every query is scoped to that company.
