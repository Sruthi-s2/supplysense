"""What other modules may use from the purchasing module (ADR 0004, rule 2)."""

import uuid
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import Connection, func, select, update

from app.modules.purchasing.models import PurchaseOrder, PurchaseOrderLine
from app.shared.tenancy import on_behalf_of

FOLLOWED_STATUSES = ("sent", "partially_received", "received")  # a supplier status only means something here


def set_supplier_status(connection: Connection, buyer_company_id: uuid.UUID, po_id: uuid.UUID,
                        supplier_status: str) -> bool:
    """Show the buyer what their connected supplier did with this PO (accepted, shipped, invoiced, ...).

    Called by the supplier's sales module, so it writes with the buying company as the context: the one place
    where a supplier's action touches the buyer's purchase order. Returns False if the buyer is no longer
    waiting on this PO (for example, it was cancelled).
    """
    with on_behalf_of(connection, buyer_company_id):
        result = connection.execute(
            update(PurchaseOrder)
            .where(PurchaseOrder.id == po_id, PurchaseOrder.status.in_(FOLLOWED_STATUSES))
            .values(supplier_status=supplier_status, supplier_status_at=func.now(), updated_at=func.now())
        )
    return result.rowcount == 1


INVOICEABLE_STATUSES = ("sent", "partially_received", "received")  # a supplier can bill for these


@dataclass(frozen=True)
class LineForMatching:
    id: uuid.UUID
    line_no: int
    description: str
    quantity: Decimal           # ordered
    unit: str
    unit_price: Decimal         # agreed on the PO
    received_quantity: Decimal  # arrived so far (goods receipts)


@dataclass(frozen=True)
class OrderForMatching:
    id: uuid.UUID
    number: str
    partner_id: uuid.UUID
    supplier_name: str
    status: str
    currency: str
    lines: dict[uuid.UUID, LineForMatching]

    @property
    def invoiceable(self) -> bool:
        return self.status in INVOICEABLE_STATUSES


def find_order_id(connection: Connection, number: str) -> uuid.UUID | None:
    """The id of the current company's purchase order with this number (PO-2026-0001), if there is one."""
    return connection.execute(select(PurchaseOrder.id).where(PurchaseOrder.number == number)).scalar_one_or_none()


def get_order_for_matching(connection: Connection, po_id: uuid.UUID) -> OrderForMatching | None:
    """A purchase order of the current company with what was ordered and received per line (three-way match)."""
    order = connection.execute(
        select(PurchaseOrder.id, PurchaseOrder.number, PurchaseOrder.partner_id, PurchaseOrder.supplier_name,
               PurchaseOrder.status, PurchaseOrder.currency).where(PurchaseOrder.id == po_id)
    ).first()
    if order is None:
        return None
    lines = connection.execute(
        select(PurchaseOrderLine.id, PurchaseOrderLine.line_no, PurchaseOrderLine.description, PurchaseOrderLine.quantity,
               PurchaseOrderLine.unit, PurchaseOrderLine.unit_price, PurchaseOrderLine.received_quantity)
        .where(PurchaseOrderLine.purchase_order_id == po_id).order_by(PurchaseOrderLine.line_no)
    ).all()
    return OrderForMatching(*order, lines={line.id: LineForMatching(*line) for line in lines})


def open_orders_for_supplier(connection: Connection, partner_id: uuid.UUID) -> list[OrderForMatching]:
    """The current company's purchase orders sent to this supplier that can still be billed, newest first."""
    ids = connection.execute(
        select(PurchaseOrder.id).where(PurchaseOrder.partner_id == partner_id,
                                       PurchaseOrder.status.in_(INVOICEABLE_STATUSES))
        .order_by(PurchaseOrder.created_at.desc()).limit(50)
    ).scalars().all()
    return [order for order in (get_order_for_matching(connection, po_id) for po_id in ids) if order is not None]
