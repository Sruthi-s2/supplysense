"""Payment-delay features, model and endpoint (no database: the service never reads one)."""

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.payment_delay import features, model

START = date(2026, 1, 1)


def invoices(customers: dict[str, int], count: int = 12) -> pd.DataFrame:
    """Each customer pays `delay` days after the due date, every 10 days an invoice of about 100."""
    rows = []
    for customer, delay in customers.items():
        for n in range(count):
            issued = START + timedelta(days=10 * n)
            due = issued + timedelta(days=30)
            rows.append({"id": f"{customer}-{n}", "customer_id": customer, "invoice_date": issued, "due_date": due,
                         "amount": 100.0 + n, "paid_on": due + timedelta(days=delay)})
    return pd.DataFrame(rows)


def test_features_use_only_what_was_known_on_the_invoice_date():
    table = features.build(invoices({"slow": 20}, count=6))
    first, fifth = table.loc["slow-0"], table.loc["slow-4"]
    assert first["prior_known"] == 0 and first["days_since_last_invoice"] == 365
    # Invoice 4 is issued on day 40: invoice 0 was due on day 30 and is 10 days overdue -> known late.
    # Invoices 1-3 are not 7 days past due yet -> unknown, but 0 counts as overdue and open.
    assert (fifth["prior_known"], fifth["prior_share_late"], fifth["open_overdue_at_issue"]) == (1, 1.0, 1)
    assert fifth["terms_days"] == 30 and fifth["days_since_last_invoice"] == 10


def test_labels():
    frame = invoices({"ok": 0, "late": 12}, count=2)
    as_of = START + timedelta(days=80)
    assert features.labels(frame, as_of).to_dict() == {"ok-0": 0, "ok-1": 0, "late-0": 1, "late-1": 1}
    assert pd.isna(features.labels(frame, START + timedelta(days=35))["late-1"])  # too early to tell


def trained(tmp_path, company_id="giftwell"):
    frame = invoices({"a": -2, "b": 0, "c": 15, "d": 25, "e": 1, "f": 30}, count=15)
    table, target = features.build(frame), features.labels(frame, date(2026, 12, 1))
    fitted = model.new_model().fit(table.loc[target.index], target.astype(int))
    model.save(tmp_path / "payment_delay" / f"{company_id}.joblib", fitted, company_id=company_id,
               company_name="Giftwell", metrics={"roc_auc": 0.9}, trained_on=len(target))
    return frame


def test_a_trained_model_ranks_slow_payers_higher_and_explains_why(tmp_path):
    frame = trained(tmp_path)
    saved = model.load(tmp_path / "payment_delay" / "giftwell.joblib")
    table = features.build(frame)
    scores = dict(zip(table.index, model.probabilities(saved["model"], table)))
    assert scores["f-14"] > 0.5 > scores["a-14"]
    risky, safe = model.reason(saved["model"], table.loc["f-14"]), model.reason(saved["model"], table.loc["a-14"])
    assert "late" in risky or "after the due date" in risky or "overdue" in risky
    assert safe.startswith("Usually pays") or safe.startswith("Nothing else overdue")
    assert model.reason(saved["model"], table.loc["a-0"]) == "New customer: no payment history yet"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "models_dir", tmp_path)
    monkeypatch.setattr(settings, "internal_token", "secret")
    return TestClient(app)


def body(frame: pd.DataFrame, company_id="giftwell", predict_for=("f-14", "a-14")):
    rows = frame.astype({"invoice_date": str, "due_date": str, "paid_on": str}).to_dict("records")
    return {"company_id": company_id, "invoices": rows, "predict_for": list(predict_for)}


def test_the_endpoint_is_internal_only(client):
    assert client.post("/v1/payment-delay/predict", json=body(invoices({"a": 0}, 2))).status_code == 401
    assert client.post("/v1/payment-delay/predict", json=body(invoices({"a": 0}, 2)),
                       headers={"X-Internal-Token": "wrong"}).status_code == 401


def test_the_endpoint_predicts_with_the_companys_own_model(client, tmp_path):
    frame = trained(tmp_path)
    answer = client.post("/v1/payment-delay/predict", json=body(frame), headers={"X-Internal-Token": "secret"}).json()
    assert answer["model"]["trained_on"] == 90 and set(answer["predictions"]) == {"f-14", "a-14"}
    assert answer["predictions"]["f-14"]["probability"] > answer["predictions"]["a-14"]["probability"]

    other = client.post("/v1/payment-delay/predict", json=body(frame, company_id="someone-else"),
                        headers={"X-Internal-Token": "secret"}).json()
    assert other == {"model": None, "predictions": {}}  # no model for that company: nothing is guessed


def test_unpaid_invoices_are_accepted(client, tmp_path):
    rows = body(trained(tmp_path))
    for row in rows["invoices"]:
        if row["id"] == "f-14":
            row["paid_on"] = None  # still open
    answer = client.post("/v1/payment-delay/predict", json=rows, headers={"X-Internal-Token": "secret"})
    assert answer.status_code == 200 and np.isfinite(answer.json()["predictions"]["f-14"]["probability"])
