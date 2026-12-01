"""Credit notes agreed in a dispute: the seller's invoice is credited and the buyer owes that much less.

Revision ID: 0012
Revises: 0011
"""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("customer_invoices", sa.Column("credit_amount", sa.Numeric(14, 2), server_default=sa.text("0"),
                                                 nullable=False), schema="sales")
    op.create_check_constraint("credit_within_total", "customer_invoices", "credit_amount >= 0 AND credit_amount <= total",
                               schema="sales")
    op.add_column("supplier_invoices", sa.Column("credited_amount", sa.Numeric(14, 2), server_default=sa.text("0"),
                                                 nullable=False), schema="payables")
    op.create_check_constraint("credit_within_total", "supplier_invoices",
                               "credited_amount >= 0 AND credited_amount <= invoice_total", schema="payables")


def downgrade() -> None:
    op.drop_constraint("ck_supplier_invoices_credit_within_total", "supplier_invoices", schema="payables")
    op.drop_column("supplier_invoices", "credited_amount", schema="payables")
    op.drop_constraint("ck_customer_invoices_credit_within_total", "customer_invoices", schema="sales")
    op.drop_column("customer_invoices", "credit_amount", schema="sales")
