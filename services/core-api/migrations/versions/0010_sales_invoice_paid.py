"""Sales: a customer invoice can be paid (set by the connected customer's payment, later also by collections).

Revision ID: 0010
Revises: 0009
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

SCHEMA = "sales"


def upgrade() -> None:
    op.add_column("customer_invoices", sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True), schema=SCHEMA)
    op.add_column("customer_invoices", sa.Column("paid_amount", sa.Numeric(14, 2), nullable=True), schema=SCHEMA)
    op.drop_constraint("ck_customer_invoices_status_allowed", "customer_invoices", schema=SCHEMA)
    op.create_check_constraint("status_allowed", "customer_invoices",
                               "status IN ('draft', 'issued', 'paid', 'cancelled')", schema=SCHEMA)


def downgrade() -> None:
    op.drop_constraint("ck_customer_invoices_status_allowed", "customer_invoices", schema=SCHEMA)
    op.create_check_constraint("status_allowed", "customer_invoices",
                               "status IN ('draft', 'issued', 'cancelled')", schema=SCHEMA)
    op.drop_column("customer_invoices", "paid_amount", schema=SCHEMA)
    op.drop_column("customer_invoices", "paid_at", schema=SCHEMA)
