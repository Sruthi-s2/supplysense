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
| `GET /me` | Who I am, and every company I can work in with my roles (needs a token) |
| `GET /companies/{company_alias}/me` | My roles in one company (passes all four checks below) |
| `GET /companies/{company_alias}/partners` | The company's partners; `?kind=customer\|supplier`, `?q=` search, `?include_archived=true` |
| `POST /companies/{company_alias}/partners` | Add an offline partner (owner or admin) |
| `GET /companies/{company_alias}/partners/{id}` | One partner (404 if it belongs to another company) |
| `PATCH /companies/{company_alias}/partners/{id}` | Change details, or archive with `{"status": "archived"}` (owner or admin) |
| `GET /companies/{company_alias}/directory/{alias}` | Look up another company by its SupplySense ID (name only) |
| `GET /companies/{company_alias}/connections` | Connection requests sent (outgoing) and received (incoming) |
| `POST /companies/{company_alias}/connections` | Ask another company to connect (owner or admin) |
| `POST /companies/{company_alias}/connections/{id}/accept` | Accept: both companies' partner records become connected (owner or admin) |
| `POST /companies/{company_alias}/connections/{id}/decline` | Decline: the sender's partner goes back to offline |
| `POST /companies/{company_alias}/connections/{id}/cancel` | The sender withdraws its request |
| `GET /companies/{company_alias}/purchase-orders` | Purchase orders, newest first; `?status=`, `?q=` search in number and supplier |
| `POST /companies/{company_alias}/purchase-orders` | Create a draft with its lines (buyer, owner or admin) |
| `GET /companies/{company_alias}/purchase-orders/{id}` | One purchase order with its lines |
| `PUT /companies/{company_alias}/purchase-orders/{id}` | Replace a draft's details and lines |
| `POST /companies/{company_alias}/purchase-orders/{id}/submit` | Approved at once if within the approval limit (or owner/admin), otherwise waits |
| `POST /companies/{company_alias}/purchase-orders/{id}/approve` | Approve a waiting order (owner or admin) |
| `POST /companies/{company_alias}/purchase-orders/{id}/reject` | Send a waiting order back to draft (owner or admin) |
| `POST /companies/{company_alias}/purchase-orders/{id}/send` | Mark an approved order as sent to the supplier |
| `POST /companies/{company_alias}/purchase-orders/{id}/cancel` | Cancel, as long as nothing has been received |
| `POST /companies/{company_alias}/purchase-orders/{id}/receipts` | Record a delivery (goods receipt `GR-2026-0001`); the PO becomes partially received or received |
| `GET /companies/{company_alias}/sales-orders` | Sales orders (`?status=`, `?q=` search) |
| `POST /companies/{company_alias}/sales-orders` | Type in an order for an offline customer (starts accepted) |
| `GET /companies/{company_alias}/sales-orders/{id}` | One sales order with lines and invoices |
| `POST /companies/{company_alias}/sales-orders/{id}/accept` · `/reject` · `/ship` · `/cancel` | Move a sales order (sales, owner or admin) |
| `POST /companies/{company_alias}/sales-orders/{id}/invoice` | Draft an invoice for a shipped order (AR, owner or admin) |
| `GET /companies/{company_alias}/customer-invoices` | Customer invoices (`?status=`, `?q=`) |
| `GET /companies/{company_alias}/customer-invoices/{id}` | One invoice with lines |
| `POST /companies/{company_alias}/customer-invoices/{id}/issue` · `/cancel` | Issue (order becomes invoiced) or cancel |
| `GET /companies/{company_alias}/supplier-invoices` | Supplier invoices (`?status=`, `?q=`) |
| `POST /companies/{company_alias}/supplier-invoices` | Type in a bill from an offline supplier against a PO; matched at once (AP, owner or admin) |
| `GET /companies/{company_alias}/supplier-invoices/{id}` | One invoice with the match result per line |
| `POST /companies/{company_alias}/supplier-invoices/{id}/recheck` · `/approve` · `/reject` · `/pay` | Match again, approve the payable total, reject, record the payment |
| `GET /companies/{company_alias}/disputes` | Disputes this company raised (buyer) or that were raised against it (seller) |
| `POST /companies/{company_alias}/disputes` | Raise a dispute about a connected supplier's invoice (AP, owner or admin) |
| `GET /companies/{company_alias}/disputes/{id}` | One dispute with its full history |
| `POST /companies/{company_alias}/disputes/{id}/propose` · `/accept` · `/decline` · `/withdraw` · `/escalate` · `/comments` | Seller proposes a credit; buyer accepts, declines or withdraws; either side escalates or comments |
| `GET /companies/{company_alias}/collections` | Unpaid customer invoices: outstanding amount, days overdue, aging buckets, last and next reminder (`?as_of=` to pretend another day) |
| `POST /companies/{company_alias}/collections/reminders/run` | Send the reminders that are due (AR, owner or admin); safe to repeat |
| `POST /companies/{company_alias}/collections/invoices/{id}/payments` | Record a payment from an offline customer (partial or full) |
| `GET /companies/{company_alias}/products` | The catalogue (`?q=` search, `?include_inactive=true`) |
| `POST /companies/{company_alias}/products` · `PATCH .../products/{id}` | Add or change a product (buyer, sales, owner or admin) |
| `POST /companies/{company_alias}/products/{id}/stock-count` | Record a stocktake (set stock on hand) |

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
| companies | `companies` | `companies`, `users`, `memberships`, `role_settings`, `directory` |
| partners | `partners` | `partners`, `connection_requests` |
| purchasing | `purchasing` | `purchase_orders`, `purchase_order_lines`, `goods_receipts`, `goods_receipt_lines`, `document_numbers` |
| sales | `sales` | `sales_orders`, `sales_order_lines`, `customer_invoices`, `customer_invoice_lines`, `document_numbers` |
| payables | `payables` | `supplier_invoices`, `supplier_invoice_lines`, `document_numbers` |
| disputes | `disputes` | `disputes`, `dispute_events`, `document_numbers` |
| collections | `collections` | `reminders` |
| catalogue | `catalogue` | `products` |

`companies.directory` is each company's public business card (SupplySense ID and name only). It is not
filtered by row-level security so companies can find each other to connect, the app account can only read it,
and a trigger keeps it in step with `companies.companies`.

In purchasing, database triggers keep two numbers right at all times: a purchase order's `total` (the sum of its
lines) and each line's `received_quantity` (the sum of what goods receipts recorded). `purchasing.next_number('PO')`
gives each company its own running numbers per year, such as `PO-2026-0001`, without two users ever getting the same one.

A purchase order's approval limit comes from `companies.role_settings` (role `buyer`, setting `po_approval_limit`,
value `{"amount": 2500}`), default 1000. Purchasing reads it, and checks the supplier, only through
`companies/public.py` and `partners/public.py`, never their tables (ADR 0004, rule 2).

A connection request belongs to two companies, so its row-level security rule is "visible if it is from my
company or to my company".

When a request is accepted or declined, the sender's partner record changes too. That one write is made with
the sender's company as the context, in a single marked place (`on_behalf_of` from `app/shared/tenancy.py`, used in
`app/modules/partners/connections.py`), and only because of a request both companies can see.

When a buyer sends a PO to a **connected** supplier, the supplier's new sales order is created at that moment
(`sales/public.py`, written with the supplier as the context). Each step the supplier takes (accept, reject, ship,
invoice) shows on the buyer's PO as `supplier_status` (`purchasing/public.py`, written with the buyer as the
context). Shipping does not record the buyer's delivery: the buyer still records the goods receipt. Both
cross-company writes use `on_behalf_of` in `app/shared/tenancy.py`, the one helper for this.

**Three-way match** (`app/modules/payables/matching.py`): each supplier invoice line is compared with its PO line
(the agreed price) and the goods receipts (what arrived). Only received quantity not already billed on another
invoice is payable, and a price up to the tolerance above the PO price is accepted (role setting
`ap / price_tolerance_percent`, default 2%); above it the payable amount uses the PO price and the invoice becomes
an exception for a person to decide. Approving above `ap / payment_approval_limit` (default 1000) needs an owner or
admin. An invoice issued to a connected customer arrives in their supplier invoices and is matched at once; their
payment marks the seller's invoice paid with the amount actually paid. Recording a delivery re-matches open
invoices for that PO.

**Disputes** belong to two companies, like connection requests: one row, visible to the buyer and the seller.
The seller proposes a credit and the buyer accepts it, so a person on each side has agreed. Accepting writes a credit
note on the seller's invoice and lowers what the buyer owes; while a dispute is open the invoice cannot be paid or
cancelled. Escalating hands it to owners and admins on both sides; a credit above the seller's
`ar / credit_note_limit` (default 500) also needs an owner or admin. Dispute history (`dispute_events`) can be added
to but never changed: the app account has no UPDATE or DELETE on it.

**Collections**: an issued invoice is reminded 3 days before its due date, on it, and 7, 14 and 30 days after.
Each run sends only the latest stage reached that was not sent yet (missed stages are skipped, never piled up),
and a stage is never sent twice (unique invoice + stage). Reminders are emailed to the customer's contact address
(locally to Mailpit, http://localhost:8025) and always recorded; they cannot be edited afterwards. The daily job
`python -m app.jobs.send_reminders` does the same for every company (a Kubernetes CronJob in the cloud):

```bash
docker compose run --rm core-api python -m app.jobs.send_reminders
```

**Catalogue**: each company's products (its own SKU, name, unit, list price, stock on hand, reorder level). Order
lines may refer to a product (`product_id`); a connected PO line reaches the supplier's product with the same SKU.
Recording a delivery adds stock, shipping an order takes it away (it may go below zero: back-ordered).

**Late-payment risk** (Collections): the core API sends the company's own invoice history to the internal ML service
(`services/ml-service`, settings `CORE_API_ML_SERVICE_URL` / `CORE_API_ML_SERVICE_TOKEN`) and shows each open invoice's
chance of being paid late with a reason. Advisory only; if the service is off or has no model for the company, nothing
is shown (`app/shared/ml_client.py`, 3-second timeout). Models are trained in `ml/notebooks`.

Each module has the same layers: `api.py` (endpoints) → `services.py` (business rules) →
`repositories.py` (database access) → `models.py` (tables), with `schemas.py` for request and response shapes.

## Run the tests

From `services/core-api`, in the `supplysense` conda environment:

```bash
pip install -r requirements-dev.txt
python -m pytest
```

Tests in `tests/db/` talk to the local PostgreSQL as the restricted `core_app` account (password taken from
`deploy/local/.env`). Start the local stack first; without it these tests are skipped, not failed.
Each test runs in a transaction that is rolled back, so the demo data is never changed.

## Token and company checks

`app/shared/auth.py` runs four checks on every request under `/companies/{company_alias}/...`:

| Check | Fails with |
| --- | --- |
| 1. Token signed by our Keycloak, not expired, issued to an allowed app | 401 |
| 2. The company alias in the URL is in the token's `organization` claim | 403 |
| 3. An active membership in `companies.memberships`, which gives the roles | 403 |
| 4. `set_tenant_context(company, user)` so row-level security filters every query | - |

Keycloak's public keys (JWKS) are downloaded once and cached, so no call to Keycloak is made per request.
Tests sign their own tokens with a test key (`tests/tokens.py`), so they do not need Keycloak.

## Row-level security

Each request tells the database who it is for, for that transaction only (`app/shared/tenancy.py`):
`app.company_id` (the chosen company) and `app.user_id` (the signed-in person). Policies in migration `0003`
then filter every query, even one without a `WHERE` clause. With no context set, nothing is visible.
