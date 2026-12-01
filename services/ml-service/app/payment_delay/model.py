"""Training, saving, loading and explaining a seller's payment-delay model.

The model is a logistic regression on scaled FEATURES: simple, fast, and each prediction can be explained by which
features pushed it up. The notebook compares it with gradient boosting and records both scores in the saved file.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from app.payment_delay.features import FEATURES, LATE_AFTER_DAYS


def new_model() -> Pipeline:
    return Pipeline([("scale", StandardScaler()),
                     ("classify", LogisticRegression(class_weight="balanced", max_iter=1000))])


def save(path: Path, model: Pipeline, *, company_id: str, company_name: str, metrics: dict, trained_on: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({
        "model": model, "features": FEATURES, "company_id": company_id, "company_name": company_name,
        "metrics": metrics, "trained_on": trained_on, "late_after_days": LATE_AFTER_DAYS,
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }, path)


def load(path: Path) -> dict | None:
    return joblib.load(path) if path.exists() else None


def reason(model: Pipeline, row: pd.Series) -> str:
    """A short, plain reason for one prediction: the feature that moved it most towards its answer
    (towards "late" for a risky invoice, towards "on time" for a safe one)."""
    if row["prior_known"] == 0:
        return "New customer: no payment history yet"
    values = row[FEATURES].to_frame().T.astype(float)
    scaled = model.named_steps["scale"].transform(values)[0]
    pushes = dict(zip(FEATURES, scaled * model.named_steps["classify"].coef_[0]))
    pushes.pop("prior_known")  # "has a history" is not a reason a person can act on
    risky = probabilities(model, values)[0] >= 0.5
    top = max(pushes, key=pushes.get) if risky else min(pushes, key=pushes.get)
    share, days = row["prior_share_late"], row["prior_mean_days_late"]
    if risky:
        return {
            "prior_share_late": f"{share:.0%} of past invoices paid late",
            "prior_mean_days_late": f"Usually pays {days:.0f} days after the due date",
            "prior_max_days_late": f"Has paid up to {row['prior_max_days_late']:.0f} days late",
            "open_overdue_at_issue": f"{int(row['open_overdue_at_issue'])} other invoice(s) overdue when this one was issued",
            "amount_log": "A large invoice",
            "amount_vs_customer_mean": f"{row['amount_vs_customer_mean']:.1f}× their usual invoice",
            "terms_days": f"{int(row['terms_days'])} days' payment terms",
            "days_since_last_invoice": "First invoice in a long while",
        }[top]
    if top == "open_overdue_at_issue":
        return "Nothing else overdue when this one was issued"
    if days <= 0:
        return f"Usually pays on time or early ({share:.0%} of past invoices late)"
    return f"Usually pays within a few days of the due date ({share:.0%} of past invoices late)"


def probabilities(model: Pipeline, features: pd.DataFrame) -> np.ndarray:
    return model.predict_proba(features[FEATURES].astype(float))[:, 1]
