# ML: training notebooks

Models are trained **here, in Jupyter notebooks run on your own machine**, so every step (data, features, model
comparison, metrics, saving) can be shown and explained. The internal ML service (`services/ml-service`) only loads the
saved models and answers predictions for the core API.

| Notebook | Model | Used in |
| --- | --- | --- |
| `notebooks/payment_delay.ipynb` | Will a customer invoice be paid more than 7 days late? One logistic regression per seller, from that seller's own invoices only. | Collections → "Late risk" |

## Run

From the repository root, with the local stack running and demo data loaded (`scripts/dev/generate_demo_companies.py`):

```bash
pip install -r ml/requirements.txt
jupyter notebook ml/notebooks/payment_delay.ipynb      # then: Run → Run All Cells
cd deploy/local && docker compose restart ml-service    # pick up the new model files
```

The notebook reads the database password from `deploy/local/.env` and connects as `core_app`, one company at a time
(row-level security), like the API. It writes `ml/models/payment_delay/<company id>.joblib`. That folder is ignored by
Git: models are rebuilt from company data, so they are not committed.

## Shared feature code

The features are defined once, in `services/ml-service/app/payment_delay/features.py`; the notebook imports that file.
Training and prediction therefore cannot compute them differently.

## Data honesty

Orders come from the real Online Retail II dataset; **payment dates are simulated** (that dataset has none). Scores show
the pipeline works on realistic orders, not that the model is accurate for real customers. Say this in the report.
