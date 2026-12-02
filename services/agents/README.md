# Agents service

SupplySense's AI agents (ADR 0004, ADR 0005): a LangGraph **supervisor** hands each question to **specialist
agents**, and every change waits for a person's approval.

```
browser ─/agents/runs─▶ gateway (adds the person's token) ─▶ agents ─▶ core API (same token)
                                                              │
                         supervisor ─delegate─▶ Collections · Payables · Procurement · Sales
                                                              │ actions: interrupt() → Approve / Reject → run
                                 Ollama (Qwen, local)  or  Bedrock / Anthropic / OpenAI (opt-in, falls back to local)
```

| Agent | Area | Actions (each needs approval) |
| --- | --- | --- |
| Supervisor | Talks to the person, answers "how does…" from the help pages, delegates | - |
| Collections | Receivables, overdue invoices, late-payment risk | Send due reminders, record a customer payment |
| Payables | Supplier invoices, three-way match exceptions, disputes, our POs | Approve for payment, raise a dispute |
| Procurement | Catalogue, low stock, suppliers, POs | Draft a purchase order |
| Sales | Customers' orders, customer invoices | Accept a new order |

**Agent Studio and workflows** (web page "Agent Studio")

| Workflow | Agent | Default time |
| --- | --- | --- |
| Morning collections: rank overdue customers, prepare due reminders | Collections | 08:00 |
| Matching exceptions: explain each exception, propose approve or dispute | Payables | 09:00 |
| Low stock: propose a draft purchase order to restock | Procurement | 07:30 |
| New customer orders: check stock, propose accepting | Sales | 08:30 |

Owners and admins turn workflows on, pick the time (`AGENTS_TIMEZONE`) or press **Run now**. A scheduler in the
service starts due workflows once a day (a database "claim" stops two copies of the service both running one).
Workflow runs have no signed-in person: the core API accepts the shared secret `AGENTS_INTERNAL_TOKEN` as a
**read-only agent member** (role `viewer`), so they can read but never change anything. Their actions wait in the
**approvals inbox**; whoever approves makes the change with their own token and roles. **Run history** shows every
run (your own conversations and all workflow runs) with its step-by-step trace.

**Document agent** (button "Read from a file" on Enter a supplier invoice)

`POST /documents/read` takes a supplier's bill (PDF, PNG, JPEG or WebP, up to 5 MB) and returns a filled-in draft:
supplier, their invoice number, dates, and the lines matched to the purchase order and its lines. With the cloud model
switched on, Bedrock (Claude) or Anthropic reads the file itself (also photos and scans), answering through a forced
`record_invoice` tool so the result is always structured; otherwise the local model reads the PDF's text (pypdf).
Fields that look wrong (a date that is not a date, lines that do not add up to the total) are flagged as uncertain,
and lines not on the PO are listed. Nothing is saved: the person checks the form and saves it as usual, and the core
API then runs three-way matching. AP, owners and admins only.

**Safety by design**

- Business data only through the core API with the signed-in person's token: roles and row-level security apply.
  Each specialist only has its own area's tools.
- Actions pause the graph (`interrupt()`); the web app shows an Approve / Reject card; the action runs only after
  approval, with the approving person's token. The HTTP call of each action is fixed in code, never chosen by the
  model. Approvals are collected before anything changes, so resuming never repeats an action.
- Prompts tell every agent that tool results are data, not instructions (prompt injection through document notes).
- Tokens are never saved; conversations are saved in the separate `agents` database (LangGraph checkpointer).
- One audit log line per run: company, user, thread, model, agents and steps (no questions or answers).

**Pieces**

| File | What it does |
| --- | --- |
| `app/main.py` | `POST /runs`, `POST /runs/{id}/resume`; Studio: `GET /studio/runs[/{id}]`, `GET/PUT /studio/workflows[/{key}]`, `POST /studio/workflows/{key}/run`; the scheduler |
| `app/graph.py` | The LangGraph graph: supervisor → specialist ⇄ act → report → supervisor → answer |
| `app/agents.py` | The supervisor and specialists: descriptions, instructions, tools |
| `app/tools.py` | Reads, and actions in two steps (prepare = check and describe; execute = after approval) |
| `app/models.py` | Local and cloud chat models, fallback, repairs for small-model slips |
| `app/rag.py` | Retrieval over `app/knowledge/*.md` with BM25 |
| `app/store.py` | Runs (conversations and workflow runs) and each company's workflow settings |
| `app/workflows.py` | The built-in workflows and when one is due |
| `app/documents.py` | The Document agent: read (cloud file or local PDF text), clean, match to the purchase order |
| `app/metrics.py` | Prometheus metrics: requests, agent runs and steps, documents read, model fallbacks |

Settings (`AGENTS_` prefix): `CORE_API_URL`, `DATABASE_URL` (empty = in memory), `OLLAMA_URL`, `OLLAMA_MODEL`,
`CLOUD_PROVIDER` (`bedrock` / `anthropic` / `openai`), `BEDROCK_REGION`, `BEDROCK_MODEL_ID`, `ANTHROPIC_API_KEY`,
`ANTHROPIC_MODEL`, `OPENAI_API_KEY`, `OPENAI_MODEL`, `MAX_AGENT_STEPS`, `MAX_DELEGATIONS`, `INTERNAL_TOKEN`,
`TIMEZONE`, `SCHEDULER_SECONDS`.

Tests use scripted chat models and a fake core API, so no LLM is needed:

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```
