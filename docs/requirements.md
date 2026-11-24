# SupplySense: objectives and requirements

## Objectives

1. One platform for buying, selling and getting paid, usable by any business in any role.
2. Fewer stuck payments: catch purchase order, delivery and invoice mismatches early and help both sides settle disputes.
3. Faster cash: predict late payments and risky customers early and recommend the next action.
4. Better planning: forecast cash and stock.
5. AI on every screen, safely: an assistant that answers only from the user's own company data and never acts without approval.
6. Production-grade architecture: multi-tenant, event-driven, secure, observable, deployable and highly available.

## Key concept

Every business deal has two sides: the seller's **order-to-cash (O2C)** is the buyer's **procure-to-pay (P2P)**.
Supply chain is the wider flow of goods through many such deals.

## Users and roles

| Group | Role | Responsibilities |
| --- | --- | --- |
| Platform team | Platform admin | Operates the platform, onboards companies, applies plans and limits; no access to company data unless granted (audited) |
| Business user | Owner / admin | Whole-business view, users and roles, approvals |
| Business user | Sales | Quotes, sales orders, customer accounts |
| Business user | Purchasing | Purchase orders, supplier selection |
| Business user | Warehouse | Receiving, shipping, stock |
| Business user | Accounts receivable | Invoices, collections, incoming payments |
| Business user | Accounts payable | Supplier invoices, matching, bill payment |
| Outside partner | Customer or supplier not on SupplySense | Email and time-limited guest link |
| Agent | Acts on behalf of a user | Scoped, short-lived permissions; every action needs approval and is audited |

## Modules

**Business:** company and users, partners, catalogue and inventory, purchasing (P2P), sales (O2C),
disputes and deductions, collections, cash and reports.

**AI:** document reader, three-way match checker, late-payment predictor, customer credit score,
cash forecast, demand forecast and low-stock alert, suspicious-invoice check, "Ask SupplySense" assistant and agents.

**Platform:** load balancer and WAF, API gateway (tenant routing, rate limits), identity, multi-tenant data
isolation, event bus, workflow and approvals, notifications, pipelines, model registry and serving,
LLM router, audit log, observability, CI/CD and deployment.

## Functional requirements

| ID | Requirement |
| --- | --- |
| F1 | Platform admin creates, configures and suspends companies and assigns plans |
| F2 | Owners invite users and assign roles; users sign in securely |
| F3 | Manage customers and suppliers, payment terms and credit limits; invite partners |
| F4 | Maintain products, prices and stock; stock moves on receipt and shipment |
| F5 | Create and approve purchase orders; record goods receipt; receive supplier invoices |
| F6 | Match purchase order, goods receipt and invoice within tolerances; flag mismatches with reasons |
| F7 | Create sales orders, ship and invoice by email, guest link or shared record |
| F8 | Record payments and apply them to invoices |
| F9 | Raise and settle disputes visible to both sides |
| F10 | Prioritise overdue invoices by risk; draft reminders that need approval |
| F11 | Show cash position, ageing and 30/60/90-day forecasts |
| F12 | Extract invoice and order fields from PDF, image, email attachment and Excel |
| F13 | Show late-payment risk and credit score with top reasons |
| F14 | Assistant answers from the company's own data with sources and proposes actions for approval |
| F15 | Audit every user action, AI suggestion and approval |
| F16 | Outside partners view, confirm and pay through a time-limited link |

## Non-functional requirements (proposed targets)

| Area | Target |
| --- | --- |
| Tenant isolation | Zero cross-tenant reads in automated tests |
| Rate limiting | Per-company limits by plan, enforced at the gateway |
| API latency | p95 under 300 ms, excluding AI calls |
| AI latency | Assistant first response p95 under 5 s; documents processed in the background under 30 s |
| Scale | 500 concurrent users across 7 to 13 companies |
| Availability | 99.5% in the demo period; rule-based fallback when a model is down |
| Security | OWASP Top 10 and OWASP LLM Top 10 reviewed; secrets never in code |
| Reliability | No duplicate reminders or payments (idempotency) |
| Observability | Metrics, logs, traces and LLM traces per company |
| Cost | Cost tracked per company and per AI request |

## Identity decision

Keycloak (OAuth 2.0 and OpenID Connect) as the identity provider, a session cookie in the browser,
short-lived scoped JWTs between services and for agents. The provider is swappable through configuration,
so a managed service (for example AWS Cognito) can replace Keycloak at deployment.
