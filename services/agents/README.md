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
| `app/main.py` | `POST /runs` (ask; new or continued conversation), `POST /runs/{id}/resume` (approve / reject) |
| `app/graph.py` | The LangGraph graph: supervisor → specialist ⇄ act → report → supervisor → answer |
| `app/agents.py` | The supervisor and specialists: descriptions, instructions, tools |
| `app/tools.py` | Reads, and actions in two steps (prepare = check and describe; execute = after approval) |
| `app/models.py` | Local and cloud chat models, fallback, repairs for small-model slips |
| `app/rag.py` | Retrieval over `app/knowledge/*.md` with BM25 |
| `app/store.py` | Which company and person each conversation belongs to |

Settings (`AGENTS_` prefix): `CORE_API_URL`, `DATABASE_URL` (empty = in memory), `OLLAMA_URL`, `OLLAMA_MODEL`,
`CLOUD_PROVIDER` (`bedrock` / `anthropic` / `openai`), `BEDROCK_REGION`, `BEDROCK_MODEL_ID`, `ANTHROPIC_API_KEY`,
`ANTHROPIC_MODEL`, `OPENAI_API_KEY`, `OPENAI_MODEL`, `MAX_AGENT_STEPS`, `MAX_DELEGATIONS`.

Tests use scripted chat models and a fake core API, so no LLM is needed:

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```
