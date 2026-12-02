"""SupplySense ML service. Internal: only the core API calls it, with the shared token.

It never reads the database. The core API sends one company's own data with each request (row-level security has
already limited it to that company) and gets predictions back.
"""

import hmac
from datetime import date

import pandas as pd
from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel, Field

from app.config import settings
from app.metrics import instrument
from app.payment_delay import features, model

app = FastAPI(title="SupplySense ML service", version="0.1.0")
instrument(app, "ml-service")


def internal_only(x_internal_token: str = Header(default="")) -> None:
    if not settings.internal_token or not hmac.compare_digest(x_internal_token, settings.internal_token):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Internal service: token required")


class Invoice(BaseModel):
    id: str
    customer_id: str
    invoice_date: date
    due_date: date
    amount: float
    paid_on: date | None = None


class PaymentDelayRequest(BaseModel):
    company_id: str
    invoices: list[Invoice] = Field(max_length=20000)  # the seller's invoices: history and open ones
    predict_for: list[str] = Field(max_length=5000)    # ids of the open invoices to score


class Prediction(BaseModel):
    probability: float
    reason: str


class ModelInfo(BaseModel):
    trained_at: str
    trained_on: int
    metrics: dict


class PaymentDelayResponse(BaseModel):
    model: ModelInfo | None  # None: no model trained for this company yet
    predictions: dict[str, Prediction]


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/v1/payment-delay/predict", response_model=PaymentDelayResponse, dependencies=[Depends(internal_only)])
def predict_payment_delay(request: PaymentDelayRequest) -> PaymentDelayResponse:
    saved = model.load(settings.models_dir / "payment_delay" / f"{request.company_id}.joblib")
    if saved is None or not request.predict_for:
        return PaymentDelayResponse(model=None if saved is None else _info(saved), predictions={})
    table = features.build(pd.DataFrame([invoice.model_dump() for invoice in request.invoices]))
    wanted = [invoice_id for invoice_id in request.predict_for if invoice_id in table.index]
    rows = table.loc[wanted]
    scores = model.probabilities(saved["model"], rows) if len(rows) else []
    return PaymentDelayResponse(model=_info(saved), predictions={
        invoice_id: Prediction(probability=round(float(score), 3), reason=model.reason(saved["model"], rows.loc[invoice_id]))
        for invoice_id, score in zip(wanted, scores)
    })


def _info(saved: dict) -> ModelInfo:
    return ModelInfo(trained_at=saved["trained_at"], trained_on=saved["trained_on"], metrics=saved["metrics"])
