"""Calls to the internal ML service. Predictions are optional: if the service is off, slow or failing, callers get
None and the page simply shows no risk (the business never waits on a model)."""

import json
import logging
import urllib.request
from datetime import date

from app.config import settings

log = logging.getLogger(__name__)
TIMEOUT_SECONDS = 3


def predict_payment_delay(company_id: str, invoices: list[dict], predict_for: list[str]) -> dict | None:
    """{"model": {...} or None, "predictions": {invoice id: {"probability", "reason"}}}, or None if unavailable."""
    if not settings.ml_service_url or not predict_for:
        return None
    body = json.dumps({"company_id": company_id, "invoices": invoices, "predict_for": predict_for},
                      default=lambda value: value.isoformat() if isinstance(value, date) else str(value)).encode()
    request = urllib.request.Request(
        f"{settings.ml_service_url.rstrip('/')}/v1/payment-delay/predict", data=body, method="POST",
        headers={"Content-Type": "application/json", "X-Internal-Token": settings.ml_service_token})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return json.loads(response.read())
    except (OSError, ValueError) as error:  # connection refused, timeout, HTTP error, bad JSON
        log.warning("ML service unavailable: %s", error)
        return None
