"""Catalogue module: each company's products (SKU, price) and how many it has in stock.

Revision ID: 0014
Revises: 0013
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

SCHEMA = "catalogue"


def upgrade() -> None:
    op.execute(f"CREATE SCHEMA {SCHEMA}")
    op.execute(f"GRANT USAGE ON SCHEMA {SCHEMA} TO core_app")
    op.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA {SCHEMA} GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO core_app")

    op.create_table(
        "products",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sku", sa.String(40), nullable=False),
        sa.Column("name", sa.String(300), nullable=False),
        sa.Column("unit", sa.String(20), server_default="each", nullable=False),
        sa.Column("unit_price", sa.Numeric(14, 4), nullable=False),
        sa.Column("currency", sa.String(3), server_default="USD", nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("stock_on_hand", sa.Numeric(14, 3), server_default=sa.text("0"), nullable=False),
        sa.Column("reorder_level", sa.Numeric(14, 3), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_products"),
        sa.UniqueConstraint("company_id", "sku", name="uq_products_company_id_sku"),
        sa.CheckConstraint("unit_price >= 0", name="unit_price_positive"),
        sa.CheckConstraint("reorder_level IS NULL OR reorder_level >= 0", name="reorder_level_positive"),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_format"),
        schema=SCHEMA,
    )
    op.create_index("ix_products_company_id_name", "products", ["company_id", "name"], schema=SCHEMA)

    op.execute(f"ALTER TABLE {SCHEMA}.products ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {SCHEMA}.products FORCE ROW LEVEL SECURITY")
    op.execute(f"""CREATE POLICY products_all ON {SCHEMA}.products FOR ALL
                   USING (company_id = tenancy.current_company_id())
                   WITH CHECK (company_id = tenancy.current_company_id())""")


def downgrade() -> None:
    op.execute(f"DROP SCHEMA {SCHEMA} CASCADE")
