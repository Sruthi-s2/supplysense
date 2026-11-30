"""What other modules may use from the purchasing module (ADR 0004, rule 2)."""

import uuid

from sqlalchemy import Connection, func, update

from app.modules.purchasing.models import PurchaseOrder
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
