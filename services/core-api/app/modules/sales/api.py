"""Endpoints of the sales module. All of them pass the four company checks (company_context)."""

import uuid

from fastapi import APIRouter, Body, Depends, Query, status

from app.modules.sales import services
from app.modules.sales.schemas import (
    InvoiceCreateIn,
    InvoiceOut,
    InvoiceStatusName,
    InvoiceSummary,
    OrderStatusName,
    RejectIn,
    SalesOrderIn,
    SalesOrderOut,
    SalesOrderSummary,
)
from app.shared.auth import CompanyContext, company_context

orders_router = APIRouter(prefix="/companies/{company_alias}/sales-orders", tags=["sales"])
invoices_router = APIRouter(prefix="/companies/{company_alias}/customer-invoices", tags=["sales"])


@orders_router.get("", response_model=list[SalesOrderSummary])
def list_orders(
    status_filter: OrderStatusName | None = Query(default=None, alias="status"),
    q: str | None = Query(default=None, max_length=100, description="Search in number, customer and reference"),
    company: CompanyContext = Depends(company_context),
):
    """Sales orders, newest first."""
    return services.list_orders(company, status_filter, q)


@orders_router.post("", response_model=SalesOrderOut, status_code=status.HTTP_201_CREATED)
def create_order(data: SalesOrderIn, company: CompanyContext = Depends(company_context)):
    """Type in an order for an offline customer (sales, owner or admin). It starts accepted."""
    return services.create_order(company, data)


@orders_router.get("/{order_id}", response_model=SalesOrderOut)
def get_order(order_id: uuid.UUID, company: CompanyContext = Depends(company_context)):
    return services.get_order(company, order_id)


@orders_router.post("/{order_id}/accept", response_model=SalesOrderOut)
def accept_order(order_id: uuid.UUID, company: CompanyContext = Depends(company_context)):
    return services.accept_order(company, order_id)


@orders_router.post("/{order_id}/reject", response_model=SalesOrderOut)
def reject_order(order_id: uuid.UUID, data: RejectIn, company: CompanyContext = Depends(company_context)):
    return services.reject_order(company, order_id, data)


@orders_router.post("/{order_id}/ship", response_model=SalesOrderOut)
def ship_order(order_id: uuid.UUID, company: CompanyContext = Depends(company_context)):
    """The whole order has been sent to the customer."""
    return services.ship_order(company, order_id)


@orders_router.post("/{order_id}/cancel", response_model=SalesOrderOut)
def cancel_order(order_id: uuid.UUID, company: CompanyContext = Depends(company_context)):
    return services.cancel_order(company, order_id)


@orders_router.post("/{order_id}/invoice", response_model=InvoiceOut, status_code=status.HTTP_201_CREATED)
def create_invoice(order_id: uuid.UUID, data: InvoiceCreateIn = Body(default_factory=InvoiceCreateIn),
                   company: CompanyContext = Depends(company_context)):
    """Draft an invoice for a shipped order (AR, owner or admin)."""
    return services.create_invoice(company, order_id, data)


@invoices_router.get("", response_model=list[InvoiceSummary])
def list_invoices(
    status_filter: InvoiceStatusName | None = Query(default=None, alias="status"),
    q: str | None = Query(default=None, max_length=100, description="Search in number, customer and reference"),
    company: CompanyContext = Depends(company_context),
):
    return services.list_invoices(company, status_filter, q)


@invoices_router.get("/{invoice_id}", response_model=InvoiceOut)
def get_invoice(invoice_id: uuid.UUID, company: CompanyContext = Depends(company_context)):
    return services.get_invoice(company, invoice_id)


@invoices_router.post("/{invoice_id}/issue", response_model=InvoiceOut)
def issue_invoice(invoice_id: uuid.UUID, company: CompanyContext = Depends(company_context)):
    """Send the invoice to the customer; the order becomes invoiced."""
    return services.issue_invoice(company, invoice_id)


@invoices_router.post("/{invoice_id}/cancel", response_model=InvoiceOut)
def cancel_invoice(invoice_id: uuid.UUID, company: CompanyContext = Depends(company_context)):
    return services.cancel_invoice(company, invoice_id)
