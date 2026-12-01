"""Features for payment-delay prediction. The ONE place they are defined: the training notebook and the service
both use this file, so training and prediction can never compute them differently.

Input: one seller's customer invoices (its own data only), one row each:
    id, customer_id, invoice_date, due_date, amount (total minus credit), paid_on (date, or empty if unpaid)

Each invoice's features use only what the seller knew ON ITS INVOICE DATE (no peeking at later payments):
how that customer paid its earlier invoices, what it still owed, and the invoice itself. Nothing about the
customer's country, name or any personal attribute is used.

Label: "late" = paid more than LATE_AFTER_DAYS days after the due date (or still unpaid that long after it).
"""

from __future__ import annotations

import math
from datetime import date

import pandas as pd

LATE_AFTER_DAYS = 7

FEATURES = [
    "prior_known",              # earlier invoices of this customer whose outcome was known
    "prior_share_late",         # ... and the share of them paid late
    "prior_mean_days_late",     # ... average days after the due date they were paid (negative = early)
    "prior_max_days_late",
    "open_overdue_at_issue",    # earlier invoices of this customer unpaid and past due on this invoice's date
    "amount_log",               # size of this invoice (log)
    "amount_vs_customer_mean",  # this invoice compared with the customer's earlier ones (1 = usual)
    "terms_days",               # days from invoice date to due date
    "days_since_last_invoice",
]


def _as_date(value) -> date | None:
    if value is None or (isinstance(value, float) and math.isnan(value)) or pd.isna(value):
        return None
    return value.date() if hasattr(value, "date") and not isinstance(value, date) else value


def outcome(due: date, paid_on: date | None, as_of: date) -> tuple[bool | None, int | None]:
    """(late?, days after due) as known on `as_of`. (None, None) when it is too early to tell."""
    if paid_on is not None and paid_on <= as_of:
        days = (paid_on - due).days
        return days > LATE_AFTER_DAYS, days
    overdue = (as_of - due).days
    if overdue > LATE_AFTER_DAYS:
        return True, overdue  # at least this late, and still unpaid
    return None, None


def build(invoices: pd.DataFrame) -> pd.DataFrame:
    """One row of FEATURES per invoice (index = invoice id)."""
    frame = invoices.copy()
    for column in ("invoice_date", "due_date", "paid_on"):
        frame[column] = frame[column].map(_as_date)
    rows = {}
    for _, mine in frame.sort_values("invoice_date").groupby("customer_id", sort=False):
        history = list(mine.itertuples())
        for position, invoice in enumerate(history):
            on = invoice.invoice_date
            earlier = [h for h in history[:position] if h.invoice_date < on]
            known = [outcome(h.due_date, h.paid_on, on) for h in earlier]
            known = [(late, days) for late, days in known if late is not None]
            overdue_open = sum(1 for h in earlier if (h.paid_on is None or h.paid_on > on) and h.due_date < on)
            amounts = [h.amount for h in earlier]
            rows[invoice.id] = {
                "prior_known": len(known),
                "prior_share_late": sum(late for late, _ in known) / len(known) if known else 0.0,
                "prior_mean_days_late": sum(days for _, days in known) / len(known) if known else 0.0,
                "prior_max_days_late": max((days for _, days in known), default=0),
                "open_overdue_at_issue": overdue_open,
                "amount_log": math.log1p(max(float(invoice.amount), 0.0)),
                "amount_vs_customer_mean": float(invoice.amount) / (sum(map(float, amounts)) / len(amounts))
                if amounts and sum(map(float, amounts)) > 0 else 1.0,
                "terms_days": (invoice.due_date - on).days,
                "days_since_last_invoice": (on - earlier[-1].invoice_date).days if earlier else 365,
            }
    return pd.DataFrame.from_dict(rows, orient="index")[FEATURES]


def labels(invoices: pd.DataFrame, as_of: date) -> pd.Series:
    """1 = late, 0 = on time, missing = not known yet (open and not yet LATE_AFTER_DAYS past due)."""
    values = {}
    for invoice in invoices.itertuples():
        late, _ = outcome(_as_date(invoice.due_date), _as_date(invoice.paid_on), as_of)
        values[invoice.id] = None if late is None else int(late)
    return pd.Series(values, dtype="Int64")
