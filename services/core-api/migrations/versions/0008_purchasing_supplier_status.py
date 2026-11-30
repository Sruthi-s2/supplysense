"""Purchasing: what a connected supplier has done with a sent purchase order (accepted, shipped, ...).

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

SCHEMA = "purchasing"
SUPPLIER_STATUSES = "'new', 'accepted', 'rejected', 'shipped', 'invoiced', 'cancelled'"


def upgrade() -> None:
    op.add_column("purchase_orders", sa.Column("supplier_status", sa.String(20), nullable=True), schema=SCHEMA)
    op.add_column("purchase_orders", sa.Column("supplier_status_at", sa.DateTime(timezone=True), nullable=True),
                  schema=SCHEMA)
    op.create_check_constraint("supplier_status_allowed", "purchase_orders",
                               f"supplier_status IS NULL OR supplier_status IN ({SUPPLIER_STATUSES})", schema=SCHEMA)


def downgrade() -> None:
    op.drop_constraint("ck_purchase_orders_supplier_status_allowed", "purchase_orders", schema=SCHEMA)
    op.drop_column("purchase_orders", "supplier_status_at", schema=SCHEMA)
    op.drop_column("purchase_orders", "supplier_status", schema=SCHEMA)
