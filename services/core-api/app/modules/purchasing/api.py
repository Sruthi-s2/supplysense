"""Endpoints of the purchasing module. All of them pass the four company checks (company_context)."""

import uuid

from fastapi import APIRouter, Depends, Query, status

from app.modules.purchasing import services
from app.modules.purchasing.schemas import (
    GoodsReceiptIn,
    POStatusName,
    PurchaseOrderIn,
    PurchaseOrderOut,
    PurchaseOrderSummary,
)
from app.shared.auth import CompanyContext, company_context

router = APIRouter(prefix="/companies/{company_alias}/purchase-orders", tags=["purchasing"])


@router.get("", response_model=list[PurchaseOrderSummary])
def list_orders(
    status_filter: POStatusName | None = Query(default=None, alias="status"),
    q: str | None = Query(default=None, max_length=100, description="Search in number and supplier name"),
    company: CompanyContext = Depends(company_context),
):
    """Purchase orders, newest first."""
    return services.list_orders(company, status_filter, q)


@router.post("", response_model=PurchaseOrderOut, status_code=status.HTTP_201_CREATED)
def create_order(data: PurchaseOrderIn, company: CompanyContext = Depends(company_context)):
    """Create a draft purchase order (buyer, owner or admin)."""
    return services.create_order(company, data)


@router.get("/{po_id}", response_model=PurchaseOrderOut)
def get_order(po_id: uuid.UUID, company: CompanyContext = Depends(company_context)):
    return services.get_order(company, po_id)


@router.put("/{po_id}", response_model=PurchaseOrderOut)
def update_order(po_id: uuid.UUID, data: PurchaseOrderIn, company: CompanyContext = Depends(company_context)):
    """Replace a draft's details and lines."""
    return services.update_order(company, po_id, data)


@router.post("/{po_id}/submit", response_model=PurchaseOrderOut)
def submit_order(po_id: uuid.UUID, company: CompanyContext = Depends(company_context)):
    """Approved straight away within the approval limit (or for owner/admin); otherwise waits for approval."""
    return services.submit_order(company, po_id)


@router.post("/{po_id}/approve", response_model=PurchaseOrderOut)
def approve_order(po_id: uuid.UUID, company: CompanyContext = Depends(company_context)):
    return services.approve_order(company, po_id)


@router.post("/{po_id}/reject", response_model=PurchaseOrderOut)
def reject_order(po_id: uuid.UUID, company: CompanyContext = Depends(company_context)):
    """Send back to draft."""
    return services.reject_order(company, po_id)


@router.post("/{po_id}/send", response_model=PurchaseOrderOut)
def send_order(po_id: uuid.UUID, company: CompanyContext = Depends(company_context)):
    """Mark as sent to the supplier."""
    return services.send_order(company, po_id)


@router.post("/{po_id}/cancel", response_model=PurchaseOrderOut)
def cancel_order(po_id: uuid.UUID, company: CompanyContext = Depends(company_context)):
    return services.cancel_order(company, po_id)


@router.post("/{po_id}/receipts", response_model=PurchaseOrderOut, status_code=status.HTTP_201_CREATED)
def receive_goods(po_id: uuid.UUID, data: GoodsReceiptIn, company: CompanyContext = Depends(company_context)):
    """Record a delivery (a goods receipt) against a sent purchase order."""
    return services.receive_goods(company, po_id, data)
