# ML service

Internal FastAPI service that serves the models trained in `ml/notebooks` (ADR 0004: AI components run as separate
services next to the core API). It has no database access and no public route: the core API sends one company's own
data with each request, with a shared token (`X-Internal-Token`), and shows the answer.

| Endpoint | What it does |
| --- | --- |
| `GET /health` | Liveness |
| `POST /v1/payment-delay/predict` | For one company: its invoice history and the open invoices to score → chance of being paid more than 7 days late, with a plain reason. No model for the company → `model: null`, no predictions. |

Models are files `<ML_SERVICE_MODELS_DIR>/payment_delay/<company id>.joblib` (locally `ml/models`, mounted read-only;
in the cloud an object-storage bucket synced into the pod). Settings: `ML_SERVICE_MODELS_DIR`,
`ML_SERVICE_INTERNAL_TOKEN`.

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```
