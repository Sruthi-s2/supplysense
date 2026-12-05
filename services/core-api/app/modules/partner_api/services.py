"""What a partner's system can do: send orders (customers) and invoices (suppliers), and read their status.

Everything sent becomes a document that waits for a person: an order is a NEW sales order for Sales to accept or
reject, an invoice is matched against our purchase order and waits for AP to approve. Nothing is accepted or paid
automatically.

Idempotency-Key: if the partner's system sends the same key again (a retry after a timeout), it gets the first
answer back and nothing is created twice.
"""

import uuid

from fastapi import HTTPException, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import insert, select

from app.modules.catalogue.public import active_products
from app.modules.companies.public import company_cards
from app.modules.partner_api.keys import PartnerCaller
from app.modules.partner_api.models import Idempotency
from app.modules.partner_api.schemas import (
    Caller, InvoiceIn, InvoiceOut, OrderIn, OrderOut, ProductOut, PurchaseOrderLineOut, PurchaseOrderOut,
)
from app.modules.partners.public import get_partner
from app.modules.payables.public import (
    AlreadyRecorded, ApiInvoiceLine, invoice_for_partner, invoices_for_partner, receive_api_invoice,
)
from app.modules.purchasing.public import open_orders_for_supplier
from app.modules.sales.public import AlreadyReceived, ApiOrderLine, order_for_partner, orders_for_partner, receive_api_order

PARTNER_INVOICE_STATUS = {"received": "in_review", "matched": "in_review", "exception": "in_review"}


def who_am_i(caller: PartnerCaller) -> Caller:
    card = company_cards(caller.connection, {caller.company_id}).get(caller.company_id)
    partner = get_partner(caller.connection, caller.partner_id)
    return Caller(company=card.name if card else "", partner=partner.name if partner else "",
                  scopes=sorted(caller.scopes))


# Idempotency ----------------------------------------------------------------------------

def replay(caller: PartnerCaller, key: str | None) -> JSONResponse | None:
    if not key:
        return None
    if len(key) > 100:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Idempotency-Key is longer than 100 characters")
    row = caller.connection.execute(select(Idempotency.status_code, Idempotency.response).where(
        Idempotency.api_key_id == caller.key_id, Idempotency.idempotency_key == key)).first()
    if row is None:
        return None
    return JSONResponse(row.response, status_code=row.status_code, headers={"Idempotent-Replayed": "true"})


def remember(caller: PartnerCaller, key: str | None, status_code: int, body) -> JSONResponse:
    content = jsonable_encoder(body)
    if key:
        caller.connection.execute(insert(Idempotency).values(
            api_key_id=caller.key_id, idempotency_key=key, company_id=caller.company_id,
            status_code=status_code, response=content))
    return JSONResponse(content, status_code=status_code)


# Orders (a customer's system) -------------------------------------------------------------

def _order_out(row: dict) -> OrderOut:
    return OrderOut.model_validate({**row, "order_reference": row["customer_reference"]})


def send_order(caller: PartnerCaller, data: OrderIn, idempotency_key: str | None) -> JSONResponse:
    caller.require_scope("orders:write")
    if (earlier := replay(caller, idempotency_key)) is not None:
        return earlier
    try:
        order_id, _ = receive_api_order(
            caller.connection, company_id=caller.company_id, partner_id=caller.partner_id,
            reference=data.order_reference.strip(), requested_date=data.requested_date, notes=data.notes,
            lines=[ApiOrderLine(sku=line.sku.strip(), quantity=line.quantity, unit_price=line.unit_price)
                   for line in data.lines])
    except AlreadyReceived as refused:
        raise HTTPException(status.HTTP_409_CONFLICT, str(refused)) from None
    except ValueError as refused:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(refused)) from None
    return remember(caller, idempotency_key, 201, get_order(caller, order_id))


def products(caller: PartnerCaller) -> list[ProductOut]:
    """What a customer's system may order: our active catalogue with list prices."""
    caller.require_scope("orders:write")
    partner = get_partner(caller.connection, caller.partner_id)
    currency = partner.currency if partner else "USD"
    return [ProductOut(sku=p.sku, name=p.name, unit=p.unit, unit_price=p.unit_price, currency=currency)
            for p in active_products(caller.connection)]


def list_orders(caller: PartnerCaller) -> list[OrderOut]:
    caller.require_scope("read")
    return [_order_out(row) for row in orders_for_partner(caller.connection, caller.partner_id)]


def get_order(caller: PartnerCaller, order_id: uuid.UUID) -> OrderOut:
    caller.require_scope("read")
    row = order_for_partner(caller.connection, order_id, caller.partner_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    return _order_out(row)


# Invoices (a supplier's system) -----------------------------------------------------------

def send_invoice(caller: PartnerCaller, data: InvoiceIn, idempotency_key: str | None) -> JSONResponse:
    caller.require_scope("invoices:write")
    if (earlier := replay(caller, idempotency_key)) is not None:
        return earlier
    try:
        invoice_id, _, _ = receive_api_invoice(
            caller.connection, company_id=caller.company_id, partner_id=caller.partner_id,
            purchase_order_number=data.purchase_order_number.strip(), invoice_number=data.invoice_number,
            invoice_date=data.invoice_date, due_date=data.due_date, notes=data.notes,
            lines=[ApiInvoiceLine(line_no=line.line_no, quantity=line.quantity, unit_price=line.unit_price)
                   for line in data.lines])
    except LookupError as missing:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(missing)) from None
    except AlreadyRecorded as refused:
        raise HTTPException(status.HTTP_409_CONFLICT, str(refused)) from None
    except ValueError as refused:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(refused)) from None
    return remember(caller, idempotency_key, 201, get_invoice(caller, invoice_id))


def purchase_orders(caller: PartnerCaller) -> list[PurchaseOrderOut]:
    """What a supplier's system may bill: our purchase orders sent to it and still open for invoicing."""
    caller.require_scope("invoices:write")
    return [PurchaseOrderOut(number=order.number, status=order.status, currency=order.currency, lines=[
        PurchaseOrderLineOut(line_no=l.line_no, description=l.description, quantity=l.quantity, unit=l.unit,
                             unit_price=l.unit_price, received_quantity=l.received_quantity)
        for l in sorted(order.lines.values(), key=lambda l: l.line_no)])
        for order in open_orders_for_supplier(caller.connection, caller.partner_id)]


def _invoice_out(row: dict) -> InvoiceOut:
    return InvoiceOut.model_validate({**row, "invoice_number": row["supplier_invoice_number"],
                                      "status": PARTNER_INVOICE_STATUS.get(row["status"], row["status"])})


def list_invoices(caller: PartnerCaller) -> list[InvoiceOut]:
    caller.require_scope("read")
    return [_invoice_out(row) for row in invoices_for_partner(caller.connection, caller.partner_id)]


def get_invoice(caller: PartnerCaller, invoice_id: uuid.UUID) -> InvoiceOut:
    caller.require_scope("read")
    row = invoice_for_partner(caller.connection, invoice_id, caller.partner_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found")
    return _invoice_out(row)
