"""Endpoints of the collections module. All of them pass the four company checks (company_context)."""

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query

from app.modules.collections import services
from app.modules.collections.schemas import PaymentIn, ReceivablesOut, RunResultOut
from app.shared.auth import CompanyContext, company_context

router = APIRouter(prefix="/companies/{company_alias}/collections", tags=["collections"])

AS_OF = Query(default=None, description="Pretend today is this date (for demos and tests); default today")


@router.get("", response_model=ReceivablesOut)
def receivables(as_of: date | None = AS_OF, company: CompanyContext = Depends(company_context)):
    """Every issued invoice with something still to pay: how late it is, aging buckets and reminders."""
    return services.receivables(company, as_of)


@router.post("/reminders/run", response_model=RunResultOut)
def run_reminders(as_of: date | None = AS_OF, company: CompanyContext = Depends(company_context)):
    """Send the reminders that are due now (AR, owner or admin). Safe to run any number of times."""
    return services.run_reminders(company, as_of)


@router.post("/invoices/{invoice_id}/payments")
def record_payment(invoice_id: uuid.UUID, data: PaymentIn, company: CompanyContext = Depends(company_context)):
    """Record money received from an offline customer (partial or full)."""
    return services.record_payment(company, invoice_id, data.amount)
