"""What other modules may use from the sales module (ADR 0004, rule 2).

The purchasing module calls these when a buyer sends or cancels a purchase order to a *connected* supplier.
Each function writes with the supplier's company as the context (on_behalf_of): the supplier's sales order
is the supplier's record, so it lives under the supplier's row-level security like everything else they own.
"""

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import Connection, func, insert, select, text, update

from app.modules.catalogue.public import find_by_sku
from app.modules.partners.public import find_connected_partner, get_partner
from app.modules.sales.models import CustomerInvoice, SalesOrder, SalesOrderLine
from app.shared.tenancy import on_behalf_of


class HandoffRefused(Exception):
    """The supplier's side cannot take the order; the message is safe to show the buyer."""


@dataclass(frozen=True)
class IncomingLine:
    purchase_order_line_id: uuid.UUID
    description: str
    quantity: Decimal
    unit: str
    unit_price: Decimal
    sku: str | None = None  # the buyer's code for a catalogue product: matched to the supplier's own product


@dataclass(frozen=True)
class IncomingOrder:
    """A buyer's purchase order, as the supplier receives it."""

    purchase_order_id: uuid.UUID
    number: str                     # becomes the sales order's customer reference
    buyer_company_id: uuid.UUID
    currency: str
    expected_date: date | None
    notes: str | None
    lines: tuple[IncomingLine, ...]


def receive_purchase_order(connection: Connection, supplier_company_id: uuid.UUID, order: IncomingOrder) -> str:
    """Create the supplier's new sales order for a sent PO. Returns its number (SO-2026-0001)."""
    with on_behalf_of(connection, supplier_company_id):
        # The supplier's own record of the buyer: it must be connected back, active, and marked as a customer.
        customer = find_connected_partner(connection, order.buyer_company_id)
        if customer is None or not customer.active:
            raise HandoffRefused("This supplier is not connected with your company any more")
        if not customer.is_customer:
            raise HandoffRefused("This supplier has not set your company up as a customer yet")

        number = connection.execute(text("SELECT sales.next_number('SO')")).scalar_one()
        sales_order_id = connection.execute(
            insert(SalesOrder).values(
                company_id=supplier_company_id, number=number, partner_id=customer.id, customer_name=customer.name,
                customer_reference=order.number, status="new", currency=order.currency,
                requested_date=order.expected_date, notes=order.notes,
                source_company_id=order.buyer_company_id, source_purchase_order_id=order.purchase_order_id,
                channel="supplysense",
            ).returning(SalesOrder.id)
        ).scalar_one()
        products = {line.sku: find_by_sku(connection, line.sku) for line in order.lines if line.sku}
        connection.execute(insert(SalesOrderLine), [
            {"company_id": supplier_company_id, "sales_order_id": sales_order_id, "line_no": number_on_order,
             "description": line.description, "quantity": line.quantity, "unit": line.unit,
             "unit_price": line.unit_price, "source_line_id": line.purchase_order_line_id,
             "product_id": products[line.sku].id if line.sku and products.get(line.sku) else None}
            for number_on_order, line in enumerate(order.lines, start=1)
        ])
    return number


def cancel_for_purchase_order(connection: Connection, supplier_company_id: uuid.UUID,
                              purchase_order_id: uuid.UUID) -> bool:
    """The buyer cancelled their PO: cancel the supplier's sales order too, unless it has already shipped.

    Returns False if it has shipped (or been invoiced): then the buyer cannot simply cancel.
    """
    with on_behalf_of(connection, supplier_company_id):
        row = connection.execute(
            select(SalesOrder.id, SalesOrder.status)
            .where(SalesOrder.source_purchase_order_id == purchase_order_id).with_for_update()
        ).first()
        if row is None or row.status in ("rejected", "cancelled"):
            return True
        if row.status in ("shipped", "invoiced"):
            return False
        connection.execute(update(SalesOrder).where(SalesOrder.id == row.id)
                           .values(status="cancelled", cancelled_at=func.now(), updated_at=func.now()))
    return True


def mark_invoice_paid(connection: Connection, seller_company_id: uuid.UUID, invoice_id: uuid.UUID,
                      amount: Decimal) -> None:
    """The connected customer paid this invoice (possibly less than billed: they pay only what they received)."""
    with on_behalf_of(connection, seller_company_id):
        connection.execute(
            update(CustomerInvoice).where(CustomerInvoice.id == invoice_id, CustomerInvoice.status == "issued")
            .values(status="paid", paid_at=func.now(), paid_amount=amount, updated_at=func.now())
        )


def apply_credit_note(connection: Connection, seller_company_id: uuid.UUID, invoice_id: uuid.UUID,
                      credit: Decimal) -> None:
    """A dispute agreed a credit on this invoice: record the credit note on the seller's invoice."""
    with on_behalf_of(connection, seller_company_id):
        connection.execute(update(CustomerInvoice).where(CustomerInvoice.id == invoice_id)
                           .values(credit_amount=credit, updated_at=func.now()))


# For the collections module -----------------------------------------------------

class PaymentRefused(Exception):
    """The payment cannot be recorded; the message is safe to show."""


@dataclass(frozen=True)
class OpenInvoice:
    """An issued customer invoice that is not fully paid yet."""

    id: uuid.UUID
    number: str
    partner_id: uuid.UUID
    customer_name: str
    customer_reference: str | None
    currency: str
    invoice_date: date
    due_date: date
    total: Decimal
    credit_amount: Decimal
    paid_amount: Decimal
    connected: bool  # a connected customer's payment arrives through SupplySense

    @property
    def outstanding(self) -> Decimal:
        return self.total - self.credit_amount - self.paid_amount


def invoice_history(connection: Connection) -> list[dict]:
    """The current company's issued and paid invoices, as the payment-delay model needs them (own data only)."""
    rows = connection.execute(
        select(CustomerInvoice.id, CustomerInvoice.partner_id, CustomerInvoice.invoice_date, CustomerInvoice.due_date,
               (CustomerInvoice.total - CustomerInvoice.credit_amount).label("amount"),
               func.date(CustomerInvoice.paid_at).label("paid_on"))
        .where(CustomerInvoice.status.in_(("issued", "paid")))
    ).all()
    return [{"id": str(row.id), "customer_id": str(row.partner_id), "invoice_date": row.invoice_date,
             "due_date": row.due_date, "amount": float(row.amount), "paid_on": row.paid_on} for row in rows]


def open_invoices(connection: Connection) -> list[OpenInvoice]:
    """The current company's issued invoices with something still to pay, oldest due date first."""
    rows = connection.execute(
        select(CustomerInvoice.id, CustomerInvoice.number, CustomerInvoice.partner_id, CustomerInvoice.customer_name,
               CustomerInvoice.customer_reference, CustomerInvoice.currency, CustomerInvoice.invoice_date,
               CustomerInvoice.due_date, CustomerInvoice.total, CustomerInvoice.credit_amount,
               func.coalesce(CustomerInvoice.paid_amount, 0).label("paid"),
               SalesOrder.source_purchase_order_id.is_not(None).label("connected"))
        .join(SalesOrder, SalesOrder.id == CustomerInvoice.sales_order_id)
        .where(CustomerInvoice.status == "issued")
        .order_by(CustomerInvoice.due_date, CustomerInvoice.number)
    ).all()
    invoices = [OpenInvoice(*row) for row in rows]
    return [invoice for invoice in invoices if invoice.outstanding > 0]


def record_customer_payment(connection: Connection, invoice_id: uuid.UUID, amount: Decimal) -> str:
    """Record money received from an offline customer. Returns the invoice status (issued, or paid when settled)."""
    invoice = next((i for i in open_invoices(connection) if i.id == invoice_id), None)
    if invoice is None:
        raise PaymentRefused("Only an issued invoice with something still to pay can receive a payment")
    if invoice.connected:
        raise PaymentRefused(f"{invoice.customer_name} is connected: their payment arrives through SupplySense")
    if amount > invoice.outstanding:
        raise PaymentRefused(f"Only {invoice.outstanding:,.2f} is still to pay")
    settled = amount == invoice.outstanding
    connection.execute(
        update(CustomerInvoice).where(CustomerInvoice.id == invoice_id)
        .values(paid_amount=invoice.paid_amount + amount, paid_at=func.now(), updated_at=func.now(),
                **({"status": "paid"} if settled else {}))
    )
    return "paid" if settled else "issued"


# Orders from a partner's own system (partner API) ----------------------------------

class AlreadyReceived(ValueError):
    """The partner sent an order it had already sent (same order reference)."""


@dataclass(frozen=True)
class ApiOrderLine:
    sku: str
    quantity: Decimal
    unit_price: Decimal | None  # their agreed price; our catalogue price if they leave it out


def receive_api_order(connection: Connection, *, company_id: uuid.UUID, partner_id: uuid.UUID, reference: str,
                      requested_date: date | None, notes: str | None, lines: list[ApiOrderLine]) -> tuple[uuid.UUID, str]:
    """An order sent by a customer's own system: it waits as a NEW sales order until Sales accepts or rejects it.

    Runs with the selling company as the context (set from the API key). Raises ValueError with a message that is
    safe to show the partner (AlreadyReceived for a repeat).
    """
    customer = get_partner(connection, partner_id)
    if customer is None or not customer.active or not customer.is_customer:
        raise ValueError("You are not set up as a customer of this company")
    if customer.connected:
        raise ValueError("You are connected on SupplySense: send purchase orders there instead")
    repeat = connection.execute(
        select(SalesOrder.number).where(SalesOrder.partner_id == partner_id, SalesOrder.customer_reference == reference,
                                        SalesOrder.status.not_in(("rejected", "cancelled")))
    ).scalar_one_or_none()
    if repeat is not None:
        raise AlreadyReceived(f"Order {reference} was already received as {repeat}")

    products = {line.sku: find_by_sku(connection, line.sku) for line in lines}
    unknown = sorted(sku for sku, product in products.items() if product is None or not product.active)
    if unknown:
        raise ValueError(f"Unknown or unavailable product codes (SKU): {', '.join(unknown)}")

    number = connection.execute(text("SELECT sales.next_number('SO')")).scalar_one()
    order_id = connection.execute(
        insert(SalesOrder).values(
            company_id=company_id, number=number, partner_id=customer.id, customer_name=customer.name,
            customer_reference=reference, status="new", channel="api", currency=customer.currency,
            requested_date=requested_date, notes=notes,
        ).returning(SalesOrder.id)
    ).scalar_one()
    connection.execute(insert(SalesOrderLine), [
        {"company_id": company_id, "sales_order_id": order_id, "line_no": line_no,
         "description": products[line.sku].name, "quantity": line.quantity, "unit": products[line.sku].unit,
         "unit_price": line.unit_price if line.unit_price is not None else products[line.sku].unit_price,
         "product_id": products[line.sku].id}
        for line_no, line in enumerate(lines, start=1)
    ])
    return order_id, number


_PARTNER_VIEW = (SalesOrder.id, SalesOrder.number, SalesOrder.customer_reference, SalesOrder.status,
                 SalesOrder.currency, SalesOrder.total, SalesOrder.rejection_reason, SalesOrder.created_at)


def order_for_partner(connection: Connection, order_id: uuid.UUID, partner_id: uuid.UUID) -> dict | None:
    """What a partner may see of its own order: number, status and total (current company)."""
    row = connection.execute(
        select(*_PARTNER_VIEW).where(SalesOrder.id == order_id, SalesOrder.partner_id == partner_id)).first()
    return dict(row._mapping) if row else None


def orders_for_partner(connection: Connection, partner_id: uuid.UUID, limit: int = 20) -> list[dict]:
    """A partner's own recent orders (any channel), newest first."""
    rows = connection.execute(select(*_PARTNER_VIEW).where(SalesOrder.partner_id == partner_id)
                              .order_by(SalesOrder.created_at.desc()).limit(limit)).all()
    return [dict(row._mapping) for row in rows]
