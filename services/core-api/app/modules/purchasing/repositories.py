"""Database access for the purchasing module. Row-level security limits every query to the current company."""

import uuid
from decimal import Decimal

from sqlalchemy import Connection, delete, func, insert, or_, select, text, update

from app.modules.purchasing.models import GoodsReceipt, GoodsReceiptLine, PurchaseOrder, PurchaseOrderLine

PO = PurchaseOrder.__table__.c
LINE = PurchaseOrderLine.__table__.c
RECEIPT = GoodsReceipt.__table__.c
RECEIPT_LINE = GoodsReceiptLine.__table__.c


def next_number(connection: Connection, document_type: str) -> str:
    return connection.execute(text("SELECT purchasing.next_number(:t)"), {"t": document_type}).scalar_one()


def list_orders(connection: Connection, status: str | None, search: str | None):
    query = select(*PO).order_by(PurchaseOrder.created_at.desc())
    if status:
        query = query.where(PurchaseOrder.status == status)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.where(or_(PurchaseOrder.number.ilike(pattern), PurchaseOrder.supplier_name.ilike(pattern)))
    return connection.execute(query).all()


def get_order(connection: Connection, po_id: uuid.UUID, *, lock: bool = False):
    query = select(*PO).where(PurchaseOrder.id == po_id)
    if lock:  # stops two people changing the same PO's status at the same moment
        query = query.with_for_update()
    return connection.execute(query).first()


def get_lines(connection: Connection, po_id: uuid.UUID):
    return connection.execute(
        select(*LINE).where(PurchaseOrderLine.purchase_order_id == po_id).order_by(PurchaseOrderLine.line_no)
    ).all()


def create_order(connection: Connection, values: dict):
    return connection.execute(insert(PurchaseOrder).values(**values).returning(*PO)).one()


def update_order(connection: Connection, po_id: uuid.UUID, values: dict):
    return connection.execute(
        update(PurchaseOrder).where(PurchaseOrder.id == po_id).values(**values, updated_at=func.now()).returning(*PO)
    ).one()


def replace_lines(connection: Connection, company_id: uuid.UUID, po_id: uuid.UUID, lines: list[dict]) -> None:
    connection.execute(delete(PurchaseOrderLine).where(PurchaseOrderLine.purchase_order_id == po_id))
    if lines:
        connection.execute(insert(PurchaseOrderLine), [
            {**line, "company_id": company_id, "purchase_order_id": po_id, "line_no": number}
            for number, line in enumerate(lines, start=1)
        ])


def total(connection: Connection, po_id: uuid.UUID) -> Decimal:
    return connection.execute(select(PurchaseOrder.total).where(PurchaseOrder.id == po_id)).scalar_one()


def create_receipt(connection: Connection, values: dict, lines: list[dict]):
    receipt = connection.execute(insert(GoodsReceipt).values(**values).returning(*RECEIPT)).one()
    connection.execute(insert(GoodsReceiptLine), [
        {**line, "company_id": values["company_id"], "goods_receipt_id": receipt.id} for line in lines
    ])  # a trigger adds each quantity to the PO line's received_quantity
    return receipt


def get_receipts(connection: Connection, po_id: uuid.UUID):
    """The PO's goods receipts (oldest first) and all their lines."""
    receipts = connection.execute(
        select(*RECEIPT).where(GoodsReceipt.purchase_order_id == po_id).order_by(GoodsReceipt.created_at, GoodsReceipt.number)
    ).all()
    lines = connection.execute(
        select(*RECEIPT_LINE).where(GoodsReceiptLine.goods_receipt_id.in_([r.id for r in receipts]))
    ).all() if receipts else []
    return receipts, lines
