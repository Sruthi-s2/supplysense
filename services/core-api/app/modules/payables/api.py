"""Endpoints of the payables module. All of them pass the four company checks (company_context)."""

import uuid

from fastapi import APIRouter, Depends, Query, status

from app.modules.payables import services
from app.modules.payables.schemas import (
    InvoiceStatusName,
    RejectIn,
    SupplierInvoiceIn,
    SupplierInvoiceOut,
    SupplierInvoiceSummary,
)
from app.shared.auth import CompanyContext, company_context

router = APIRouter(prefix="/companies/{company_alias}/supplier-invoices", tags=["payables"])


@router.get("", response_model=list[SupplierInvoiceSummary])
def list_invoices(
    status_filter: InvoiceStatusName | None = Query(default=None, alias="status"),
    q: str | None = Query(default=None, max_length=100, description="Search numbers, supplier and PO"),
    company: CompanyContext = Depends(company_context),
):
    return services.list_invoices(company, status_filter, q)


@router.post("", response_model=SupplierInvoiceOut, status_code=status.HTTP_201_CREATED)
def create_invoice(data: SupplierInvoiceIn, company: CompanyContext = Depends(company_context)):
    """Type in a bill from an offline supplier against one of your POs (AP, owner or admin). Matched at once."""
    return services.create_invoice(company, data)


@router.get("/{invoice_id}", response_model=SupplierInvoiceOut)
def get_invoice(invoice_id: uuid.UUID, company: CompanyContext = Depends(company_context)):
    return services.get_invoice(company, invoice_id)


@router.post("/{invoice_id}/recheck", response_model=SupplierInvoiceOut)
def recheck(invoice_id: uuid.UUID, company: CompanyContext = Depends(company_context)):
    """Run the three-way match again (for example after a delivery or a price-tolerance change)."""
    return services.recheck(company, invoice_id)


@router.post("/{invoice_id}/approve", response_model=SupplierInvoiceOut)
def approve(invoice_id: uuid.UUID, company: CompanyContext = Depends(company_context)):
    """Approve paying the payable total (never more than was received, at the agreed price)."""
    return services.approve(company, invoice_id)


@router.post("/{invoice_id}/reject", response_model=SupplierInvoiceOut)
def reject(invoice_id: uuid.UUID, data: RejectIn, company: CompanyContext = Depends(company_context)):
    return services.reject(company, invoice_id, data)


@router.post("/{invoice_id}/pay", response_model=SupplierInvoiceOut)
def pay(invoice_id: uuid.UUID, company: CompanyContext = Depends(company_context)):
    return services.pay(company, invoice_id)
