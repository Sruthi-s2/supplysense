# SupplySense

One network where businesses buy, sell, match invoices and collect cash, with AI agents that propose and people who
decide. Master's in Artificial Intelligence capstone, Kent State University · Sruthi Ganji · December 2026.

- **Procure-to-pay (buying):** purchase orders, goods received, supplier invoices, three-way match, payment, disputes.
- **Order-to-cash (selling):** sales orders, shipping, customer invoices, collections, credit notes.
- **Partner network:** a purchase order sent to a connected company arrives as its sales order; nobody re-types it.
  Partners that are not on SupplySense send documents by email (Document inbox) or from their own system (Partner API).
- **AI:** a LangGraph supervisor with Collections, Payables, Procurement and Sales agents, plus a Document agent that
  reads PDFs, Excel files and email. Every action waits for a person to approve it.
- **ML:** a payment-delay model (logistic regression) shows on Collections who is likely to pay late, and why.
- **Multi-tenant and safe:** each company's data is isolated by PostgreSQL row-level security; seven roles per company.

Everything runs locally with one Docker Compose command.

## Screenshots

| | |
| --- | --- |
| **Agent Studio: ask an agent**<br>The Collections agent ranks who to chase first and shows every step and tool call. It changes nothing without approval. | **Onboarding a company**<br>No self sign-up: the platform admin onboards a business from its demo request, and the owner gets an invitation. |
| ![Agent Studio](docs/screenshots/agent_studio.png) | ![Onboarding](docs/screenshots/onboarding.png) |
| **Sales orders from every source**<br>One list with a Source column: SupplySense, Partner API, Email, Typed in. Each waits in *To approve*. | **Document inbox**<br>The Document agent reads emailed PDFs and Excel files into drafts; a person approves them. |
| ![Sales orders](docs/screenshots/sales_orders.png) | ![Document inbox](docs/screenshots/document_inbox.png) |
| **Collections with late-payment risk**<br>Invoices ranked by the ML model, each with a plain reason. | **Partner API access**<br>Keys shown once, stored as a hash, scoped, with an audit log of every call. |
| ![Collections](docs/screenshots/collections.png) | ![API key](docs/screenshots/api_key.png) |
| **A partner's own system (demo page)**<br>Sends an order through the Partner API and sees its status. | **Disputes between buyer and seller**<br>The seller proposes a credit; the buyer decides. |
| ![Partner portal](docs/screenshots/partner_portal.png) | ![Disputes](docs/screenshots/disputes.png) |
| **Purchase orders** | **Catalogue and stock** |
| ![Purchase orders](docs/screenshots/purchase_orders.png) | ![Catalogue](docs/screenshots/catalogue.png) |
| **Team and roles** | **Platform admin: companies** |
| ![Team and roles](docs/screenshots/team_roles.png) | ![Companies](docs/screenshots/companies.png) |
| **Platform admin: cloud AI is opt-in** | **Grafana: operations and AI agents** |
| ![Admin console](docs/screenshots/admin_console.png) | ![Grafana](docs/screenshots/grafana.png) |
| **Grafana: AI agents and human-in-the-loop** | **Keycloak: one organization per company** |
| ![Grafana AI agents](docs/screenshots/grafana_agents.png) | ![Keycloak](docs/screenshots/keycloak.png) |


---

## Quick start (about 20 minutes, most of it downloads)

### 1. Install

| Tool | Why | Notes |
| --- | --- | --- |
| [Docker Desktop](https://www.docker.com/products/docker-desktop/) | Runs the 12 containers | Give it at least 8 GB of memory (Settings → Resources) |
| Python 3.12 | Runs the seed scripts | e.g. `conda create -n supplysense python=3.12 -y && conda activate supplysense` |
| [Ollama](https://ollama.com) *(optional)* | Local AI model for the agents | Without it the app works; only the AI chat cannot answer |

### 2. Settings

```bash
cd deploy/local
cp .env.example .env
```

Open `.env` and replace every `change-me-…` value with a password of your choice (any text works locally).
`DEMO_USER_PASSWORD` must differ from all the others. Leave the cloud AI keys empty.

### 3. Start everything

```bash
docker compose up -d --build     # first time: 5–10 minutes to build and download
docker compose ps                # wait until core-api, postgres and redis show "healthy"
```

Keycloak (the login server) needs about a minute after the first start.

### 4. Load the demo companies and people

From the repository root, in a second terminal:

```bash
pip install -r scripts/dev/requirements.txt
python scripts/dev/seed_keycloak.py          # companies, users and logins
python scripts/dev/seed_core_db.py           # partners, orders, invoices, a dispute, an overdue invoice
python scripts/dev/seed_ember_catalogue.py   # Ember Roasters' products and stock
```

All three are safe to run again.

### 5. Sign in

Open **http://localhost:8000** and sign in as **priya** (owner of Ember Roasters). Every demo user's password is
`SEED_USER_PASSWORD` from your `.env`.

| User | Company | Role |
| --- | --- | --- |
| sam | SupplySense | platform admin: demo requests, onboarding companies, AI settings |
| priya | Ember Roasters (coffee roaster) | owner: every page |
| omar | Ember Roasters | admin |
| ben · nina · sofia · ava | Ember Roasters | buyer · accounts payable · sales · accounts receivable |
| maya | Corner Cup Cafes (Ember's connected customer) | owner and accounts payable |
| dana | Ember and Corner Cup | several roles in two companies |

Each person sees only the pages and agents of their own roles.

### 6. Optional extras

**AI agents on the local model** (needed for Agent Studio and the agents panel to answer):

```bash
ollama pull qwen2.5:7b                       # about 4.7 GB, once
cd deploy/local && docker compose restart agents
```

Answers are slow on a laptop. A cloud model (Claude) is used only if you add a key in `.env`, the
platform admin (sam) makes it available and the company owner opts in.

**Payment-risk column on Collections** (the ML model):

1. Download the UCI Online Retail II dataset (see `data/README.md`) into `data/raw/`.
2. `python scripts/dev/generate_demo_companies.py` builds Giftwell Wholesale and its customers from the real orders.
3. Run `ml/notebooks/payment_delay.ipynb` (see `ml/README.md`), then `docker compose restart ml-service`.
4. Sign in as **grace** (Giftwell Wholesale) and open Collections.

---

## What to try

| Scenario | Steps |
| --- | --- |
| Partner network | maya (Corner Cup) raises and sends a purchase order to Ember → priya sees it in Sales orders → **To approve**, accepts, ships and invoices → the invoice arrives in Corner Cup's Supplier invoices, matched against what was received. |
| Order by email | `python scripts/dev/send_demo_mail.py <folder with demo PDFs>` (the `demo_documents` folder of the submission) → as sofia, Document inbox → **Check email** → approve the draft → it becomes a sales order with Source **Email**. |
| Order from a partner's own system | As priya: Partners → ⋯ next to Blue Door Cafe → **API access** → Create key → **Open the partner demo page** (http://localhost:8000/partner-portal), paste the key, send an order → it appears in Sales orders → To approve with Source **Partner API**. |
| Three-way match and disputes | As nina: Supplier invoices and Matching show matched bills and exceptions (missing goods, high price); Disputes shows a credit being agreed with Corner Cup. |
| Collections with AI | As ava: Collections → ask the Collections agent who to chase first → it drafts reminders → approve → read them in Mailpit. |
| Connecting companies | As an owner: Partners → **Connect company** with the other company's SupplySense ID → they get an email, a menu badge and an Accept/Decline banner. |
| Onboarding | Landing page → Request a demo → as sam: Demo requests → onboard the company → the owner's invite arrives in Mailpit. |

## Addresses

| What | Address |
| --- | --- |
| SupplySense app | http://localhost:8000 |
| Partner demo page (plays a partner's own system) | http://localhost:8000/partner-portal |
| Emails (Mailpit catches every email) | http://localhost:8025 |
| Keycloak admin (login server) | http://localhost:8080 · `KEYCLOAK_ADMIN` / `KEYCLOAK_ADMIN_PASSWORD` |
| Grafana dashboard | http://localhost:3000 · `admin` / `GRAFANA_ADMIN_PASSWORD` |
| Prometheus (every service should be UP) | http://localhost:9090/targets |
| Core API documentation | http://localhost:8001/docs |

## Run the tests

```bash
cd services/core-api && pip install -r requirements-dev.txt && python -m pytest -q   # needs the stack running
cd services/gateway && pip install -r requirements-dev.txt && python -m pytest -q
cd services/agents && pip install -r requirements-dev.txt && python -m pytest -q
cd services/ml-service && pip install -r requirements-dev.txt && python -m pytest -q
cd apps/web && npm ci && npx tsc -b --noEmit && npx vitest run
```

About 340 automated tests: business rules (matching, invoices, disputes, partner API), roles, tenant isolation, agent
routing and approvals, login and sessions, pages by role, and the model's features.

## How it is built

| Part | Technology |
| --- | --- |
| Web app | React, Vite, Tailwind CSS, shadcn/ui, served by nginx |
| Gateway | FastAPI: login with Keycloak, session cookie, origin check, rate limits, routing, Partner API keys |
| Core API | FastAPI, SQLAlchemy, Alembic; a modular monolith (companies, partners, purchasing, sales, payables, disputes, collections, catalogue, partner API) |
| Data | PostgreSQL 16 with row-level security; Redis for sessions and rate limits |
| Identity | Keycloak (OpenID Connect), one organization per company |
| AI agents | LangGraph supervisor and specialists; local Qwen 2.5 through Ollama, or Claude when switched on |
| ML | scikit-learn notebook; a small FastAPI service serves the model |
| Operations | Docker Compose, Prometheus, Grafana, Mailpit |

The design decisions are written down in `docs/decisions/` (ADRs 0001–0007). Each folder has its own README:
`deploy/local`, `services/core-api`, `services/gateway`, `services/agents`, `services/ml-service`, `apps/web`,
`ml`, `scripts/dev`, `data`.

```
apps/web/            React web app
services/gateway/    front door: login, sessions, routing, Partner API route
services/core-api/   business modules, database migrations, tests
services/agents/     AI agents, Document inbox, scheduled checks
services/ml-service/ serves the payment-delay model
ml/                  training notebook (models are saved to ml/models, not committed)
deploy/local/        Docker Compose, Keycloak realm, Prometheus and Grafana settings
scripts/dev/         seed data and helpers (local only)
docs/                requirements, design decisions (ADRs), weekly log
```

## Troubleshooting

| Problem | Fix |
| --- | --- |
| Sign-in page does not load | Keycloak is still starting: wait a minute, check `docker compose logs --tail=40 keycloak` |
| "Not signed in" after signing in | Run `python scripts/dev/seed_keycloak.py` again (it sets the gateway's login secret), then reload |
| A port is already in use (5432, 6379, 8000, 8080…) | Stop the other program using it, or change the port in `docker-compose.yml` |
| The AI chat does not answer | Install Ollama and `ollama pull qwen2.5:7b`; check `OLLAMA_MODEL` in `.env`; `docker compose restart agents` |
| Collections shows no risk column | No model yet: see "Payment-risk column" above (Ember shows none by design; Giftwell has the history) |
| Start completely fresh | `docker compose down -v` (deletes all local data), `docker compose up -d --build`, then the seed scripts again |

## Security notes

- Passwords and keys live only in `deploy/local/.env`, which is never committed.
- The seed scripts and the `supplysense-dev-cli` login client are for local use only.
- Agents and the ML service have no public port; agents act with the signed-in person's own permissions, and every
  action waits for approval.

## Status

Runs locally; not deployed to the cloud. The planned AWS mapping (ECS, RDS, ElastiCache, SES, Secrets Manager,
Bedrock, CloudWatch) is in the final report.
