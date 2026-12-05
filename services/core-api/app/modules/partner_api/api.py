"""Endpoints of the partner API module.

    /companies/{alias}/partners/{partner_id}/api-keys   our owners and admins manage a partner's key
    /partner-api/v1/...                                 the partner's own system, with its key (X-API-Key)
"""

import uuid

from fastapi import APIRouter, Depends, Header, Query, status

from app.modules.partner_api import keys, services
from app.modules.partner_api.keys import PartnerCaller, partner_caller
from app.modules.partner_api.schemas import (
    ApiCallOut, ApiKeyCreate, ApiKeyCreated, ApiKeyOut, Caller, InvoiceIn, InvoiceOut, OrderIn, OrderOut, ProductOut,
    PurchaseOrderOut,
)
from app.shared.auth import CompanyContext, company_context

keys_router = APIRouter(prefix="/companies/{company_alias}/partners/{partner_id}/api-keys", tags=["partner API keys"])


@keys_router.get("", response_model=list[ApiKeyOut])
def list_keys(partner_id: uuid.UUID, company: CompanyContext = Depends(company_context)):
    return keys.list_keys(company, partner_id)


@keys_router.post("", response_model=ApiKeyCreated, status_code=status.HTTP_201_CREATED)
def create_key(partner_id: uuid.UUID, data: ApiKeyCreate | None = None,
               company: CompanyContext = Depends(company_context)):
    return keys.create_key(company, partner_id, data or ApiKeyCreate())


@keys_router.post("/{key_id}/revoke", response_model=ApiKeyOut)
def revoke_key(partner_id: uuid.UUID, key_id: uuid.UUID, company: CompanyContext = Depends(company_context)):
    return keys.revoke_key(company, partner_id, key_id)


@keys_router.get("/calls", response_model=list[ApiCallOut])
def recent_calls(partner_id: uuid.UUID, limit: int = Query(default=20, ge=1, le=100),
                 company: CompanyContext = Depends(company_context)):
    return keys.recent_calls(company, partner_id, limit)


partner_router = APIRouter(prefix="/partner-api/v1", tags=["partner API"])
IdempotencyKey = Header(default=None, alias="Idempotency-Key")


@partner_router.get("/me", response_model=Caller)
def who_am_i(caller: PartnerCaller = Depends(partner_caller)):
    return services.who_am_i(caller)


@partner_router.get("/products", response_model=list[ProductOut])
def products(caller: PartnerCaller = Depends(partner_caller)):
    return services.products(caller)


@partner_router.get("/orders", response_model=list[OrderOut])
def list_orders(caller: PartnerCaller = Depends(partner_caller)):
    return services.list_orders(caller)


@partner_router.post("/orders", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def send_order(data: OrderIn, idempotency_key: str | None = IdempotencyKey,
               caller: PartnerCaller = Depends(partner_caller)):
    return services.send_order(caller, data, idempotency_key)


@partner_router.get("/orders/{order_id}", response_model=OrderOut)
def get_order(order_id: uuid.UUID, caller: PartnerCaller = Depends(partner_caller)):
    return services.get_order(caller, order_id)


@partner_router.get("/purchase-orders", response_model=list[PurchaseOrderOut])
def purchase_orders(caller: PartnerCaller = Depends(partner_caller)):
    return services.purchase_orders(caller)


@partner_router.get("/invoices", response_model=list[InvoiceOut])
def list_invoices(caller: PartnerCaller = Depends(partner_caller)):
    return services.list_invoices(caller)


@partner_router.post("/invoices", response_model=InvoiceOut, status_code=status.HTTP_201_CREATED)
def send_invoice(data: InvoiceIn, idempotency_key: str | None = IdempotencyKey,
                 caller: PartnerCaller = Depends(partner_caller)):
    return services.send_invoice(caller, data, idempotency_key)


@partner_router.get("/invoices/{invoice_id}", response_model=InvoiceOut)
def get_invoice(invoice_id: uuid.UUID, caller: PartnerCaller = Depends(partner_caller)):
    return services.get_invoice(caller, invoice_id)
