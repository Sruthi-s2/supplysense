"""Business rules of the purchasing module.

How a purchase order moves:
    draft ──submit──▶ approved                       (total within the approval limit, or owner/admin)
    draft ──submit──▶ pending_approval ──approve──▶ approved
                                        └─reject──▶ draft
    approved ──send──▶ sent ──receive──▶ partially_received ──receive──▶ received
    any status before anything is received ──cancel──▶ cancelled

Connected suppliers: sending a PO to a supplier that is connected on SupplySense also creates the supplier's
incoming sales order (sales/public.py). From then on the PO shows the supplier's progress (supplier_status),
which the sales module updates. Cancelling such a PO cancels their sales order too, unless it has shipped.
"""

import uuid
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func

from app.modules.catalogue.public import change_stock, check_products, get_product as get_catalogue_product
from app.modules.companies.public import role_setting
from app.modules.partners.public import get_partner
from app.modules.payables.public import rematch_purchase_order
from app.modules.purchasing import repositories
from app.modules.sales.public import HandoffRefused, IncomingLine, IncomingOrder, cancel_for_purchase_order, \
    receive_purchase_order
from app.modules.purchasing.schemas import (
    GoodsReceiptIn,
    GoodsReceiptOut,
    LineOut,
    PurchaseOrderIn,
    PurchaseOrderOut,
    PurchaseOrderSummary,
)
from app.shared.auth import CompanyContext

CREATE_ROLES = ("buyer", "owner", "admin")     # who can create, edit, submit, send, cancel and record deliveries
APPROVE_ROLES = ("owner", "admin")              # who can approve, and who never needs approval
DEFAULT_APPROVAL_LIMIT = Decimal("1000")        # changeable per company: role setting buyer / po_approval_limit


def approval_limit(company: CompanyContext) -> Decimal:
    value = role_setting(company.connection, company.company_id, "buyer", "po_approval_limit")
    return Decimal(str(value["amount"])) if value and "amount" in value else DEFAULT_APPROVAL_LIMIT


# Reading -----------------------------------------------------------------

def list_orders(company: CompanyContext, status_filter: str | None, search: str | None) -> list[PurchaseOrderSummary]:
    rows = repositories.list_orders(company.connection, status_filter, search)
    return [PurchaseOrderSummary.model_validate(row) for row in rows]


def get_order(company: CompanyContext, po_id: uuid.UUID) -> PurchaseOrderOut:
    order = repositories.get_order(company.connection, po_id)
    if order is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Purchase order not found")
    lines = [LineOut.model_validate(line) for line in repositories.get_lines(company.connection, po_id)]
    receipts, receipt_lines = repositories.get_receipts(company.connection, po_id)
    receipts_out = [
        GoodsReceiptOut.model_validate({
            **receipt._mapping,
            "lines": [line for line in receipt_lines if line.goods_receipt_id == receipt.id],
        })
        for receipt in receipts
    ]
    return PurchaseOrderOut.model_validate({
        **order._mapping, "lines": lines, "receipts": receipts_out, "approval_limit": approval_limit(company),
    })


# Creating and editing a draft --------------------------------------------

def _supplier(company: CompanyContext, partner_id: uuid.UUID):
    partner = get_partner(company.connection, partner_id)
    if partner is None or not partner.active:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose an active partner")
    if not partner.is_supplier:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{partner.name} is not one of your suppliers")
    return partner


def _check_lines(company: CompanyContext, data: PurchaseOrderIn) -> None:
    try:
        check_products(company.connection, {line.product_id for line in data.lines if line.product_id})
    except ValueError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None


def create_order(company: CompanyContext, data: PurchaseOrderIn) -> PurchaseOrderOut:
    company.require_role(*CREATE_ROLES)
    supplier = _supplier(company, data.partner_id)
    _check_lines(company, data)
    order = repositories.create_order(company.connection, {
        "company_id": company.company_id,
        "number": repositories.next_number(company.connection, "PO"),
        "partner_id": supplier.id,
        "supplier_name": supplier.name,
        "currency": supplier.currency,
        "expected_date": data.expected_date,
        "notes": data.notes,
        "created_by": company.principal.user_id,
    })
    repositories.replace_lines(company.connection, company.company_id, order.id,
                               [line.model_dump() for line in data.lines])
    return get_order(company, order.id)


def update_order(company: CompanyContext, po_id: uuid.UUID, data: PurchaseOrderIn) -> PurchaseOrderOut:
    company.require_role(*CREATE_ROLES)
    order = _locked(company, po_id, allowed=("draft",), action="edited")
    supplier = _supplier(company, data.partner_id)
    _check_lines(company, data)
    repositories.update_order(company.connection, order.id, {
        "partner_id": supplier.id, "supplier_name": supplier.name, "currency": supplier.currency,
        "expected_date": data.expected_date, "notes": data.notes,
    })
    repositories.replace_lines(company.connection, company.company_id, order.id,
                               [line.model_dump() for line in data.lines])
    return get_order(company, order.id)


# Moving through the steps -------------------------------------------------

def submit_order(company: CompanyContext, po_id: uuid.UUID) -> PurchaseOrderOut:
    company.require_role(*CREATE_ROLES)
    order = _locked(company, po_id, allowed=("draft",), action="submitted")
    if not repositories.get_lines(company.connection, po_id):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Add at least one line before submitting")

    total = repositories.total(company.connection, po_id)
    if company.has_role(*APPROVE_ROLES) or total <= approval_limit(company):
        repositories.update_order(company.connection, order.id, {
            "status": "approved", "approved_by": company.principal.user_id, "approved_at": func.now(),
        })
    else:
        repositories.update_order(company.connection, order.id, {"status": "pending_approval"})
    return get_order(company, po_id)


def approve_order(company: CompanyContext, po_id: uuid.UUID) -> PurchaseOrderOut:
    company.require_role(*APPROVE_ROLES)
    _locked(company, po_id, allowed=("pending_approval",), action="approved")
    repositories.update_order(company.connection, po_id, {
        "status": "approved", "approved_by": company.principal.user_id, "approved_at": func.now(),
    })
    return get_order(company, po_id)


def reject_order(company: CompanyContext, po_id: uuid.UUID) -> PurchaseOrderOut:
    """Sends it back to draft so the buyer can change it."""
    company.require_role(*APPROVE_ROLES)
    _locked(company, po_id, allowed=("pending_approval",), action="rejected")
    repositories.update_order(company.connection, po_id, {"status": "draft"})
    return get_order(company, po_id)


def send_order(company: CompanyContext, po_id: uuid.UUID) -> PurchaseOrderOut:
    company.require_role(*CREATE_ROLES)
    order = _locked(company, po_id, allowed=("approved",), action="sent")
    values = {"status": "sent", "sent_at": func.now()}

    supplier = get_partner(company.connection, order.partner_id)
    if supplier is not None and supplier.connected:  # deliver it straight into the supplier's sales orders
        lines = repositories.get_lines(company.connection, po_id)
        incoming = IncomingOrder(
            purchase_order_id=order.id, number=order.number, buyer_company_id=company.company_id,
            currency=order.currency, expected_date=order.expected_date, notes=order.notes,
            lines=tuple(IncomingLine(line.id, line.description, line.quantity, line.unit, line.unit_price,
                                     _sku(company, line.product_id)) for line in lines),
        )
        try:
            receive_purchase_order(company.connection, supplier.linked_company_id, incoming)
        except HandoffRefused as refused:
            raise HTTPException(status.HTTP_409_CONFLICT, str(refused)) from None
        values.update(supplier_status="new", supplier_status_at=func.now())

    repositories.update_order(company.connection, po_id, values)
    return get_order(company, po_id)


def cancel_order(company: CompanyContext, po_id: uuid.UUID) -> PurchaseOrderOut:
    company.require_role(*CREATE_ROLES)
    order = _locked(company, po_id, allowed=("draft", "pending_approval", "approved", "sent"), action="cancelled")
    if any(line.received_quantity > 0 for line in repositories.get_lines(company.connection, po_id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Goods have already been received for this purchase order")
    if order.supplier_status is not None:  # a connected supplier has it as a sales order
        supplier = get_partner(company.connection, order.partner_id)
        if supplier is not None and supplier.linked_company_id is not None and \
                not cancel_for_purchase_order(company.connection, supplier.linked_company_id, po_id):
            raise HTTPException(status.HTTP_409_CONFLICT,
                                "The supplier has already shipped this order; record the delivery or raise a dispute")
    repositories.update_order(company.connection, po_id, {"status": "cancelled", "cancelled_at": func.now()})
    return get_order(company, po_id)


def receive_goods(company: CompanyContext, po_id: uuid.UUID, data: GoodsReceiptIn) -> PurchaseOrderOut:
    """Record a delivery. The PO becomes partially_received, or received once every line has fully arrived."""
    company.require_role(*CREATE_ROLES)
    _locked(company, po_id, allowed=("sent", "partially_received"), action="received against")

    po_lines = {line.id: line for line in repositories.get_lines(company.connection, po_id)}
    arriving: dict[uuid.UUID, Decimal] = {}
    for line in data.lines:
        if line.purchase_order_line_id not in po_lines:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A delivery line is not on this purchase order")
        arriving[line.purchase_order_line_id] = arriving.get(line.purchase_order_line_id, Decimal(0)) + line.quantity
    for line_id, quantity in arriving.items():
        line = po_lines[line_id]
        still_open = line.quantity - line.received_quantity
        if quantity > still_open:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"Line {line.line_no} ({line.description}): only {still_open.normalize():f} {line.unit} still to come",
            )

    values = {
        "company_id": company.company_id,
        "number": repositories.next_number(company.connection, "GR"),
        "purchase_order_id": po_id,
        "notes": data.notes,
        "created_by": company.principal.user_id,
    }
    if data.received_date:
        values["received_date"] = data.received_date
    repositories.create_receipt(company.connection, values, [
        {"purchase_order_line_id": line_id, "quantity": quantity} for line_id, quantity in arriving.items()
    ])

    # Stock: what arrived is now on the shelf (products from the catalogue only).
    stock = {}
    for line_id, quantity in arriving.items():
        product_id = po_lines[line_id].product_id
        if product_id:
            stock[product_id] = stock.get(product_id, Decimal(0)) + quantity
    change_stock(company.connection, stock)

    lines = repositories.get_lines(company.connection, po_id)  # received_quantity is now updated by the trigger
    complete = all(line.received_quantity >= line.quantity for line in lines)
    repositories.update_order(company.connection, po_id, {"status": "received" if complete else "partially_received"})
    rematch_purchase_order(company.connection, po_id)  # an invoice waiting for these goods may now match
    return get_order(company, po_id)


def _sku(company: CompanyContext, product_id: uuid.UUID | None) -> str | None:
    """The buyer's SKU for a catalogue product: the supplier finds its own product by the same code."""
    product = get_catalogue_product(company.connection, product_id) if product_id else None
    return product.sku if product else None


def _locked(company: CompanyContext, po_id: uuid.UUID, *, allowed: tuple[str, ...], action: str):
    order = repositories.get_order(company.connection, po_id, lock=True)
    if order is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Purchase order not found")
    if order.status not in allowed:
        readable = order.status.replace("_", " ")
        raise HTTPException(status.HTTP_409_CONFLICT, f"A {readable} purchase order cannot be {action}")
    return order
