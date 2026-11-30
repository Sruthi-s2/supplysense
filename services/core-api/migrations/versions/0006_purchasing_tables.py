"""Purchasing module: purchase orders, their lines, goods receipts, document numbers, triggers and row-level security.

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

SCHEMA = "purchasing"
TABLES = ["document_numbers", "purchase_orders", "purchase_order_lines", "goods_receipts", "goods_receipt_lines"]
STATUSES = "'draft', 'pending_approval', 'approved', 'sent', 'partially_received', 'received', 'cancelled'"


def uuid_col(name: str, **kwargs) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), nullable=kwargs.pop("nullable", False), **kwargs)


def upgrade() -> None:
    op.execute(f"CREATE SCHEMA {SCHEMA}")
    op.execute(f"GRANT USAGE ON SCHEMA {SCHEMA} TO core_app")
    op.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA {SCHEMA} GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO core_app")
    op.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA {SCHEMA} GRANT USAGE, SELECT ON SEQUENCES TO core_app")
    op.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA {SCHEMA} GRANT EXECUTE ON FUNCTIONS TO core_app")

    op.create_table(
        "document_numbers",
        uuid_col("company_id"),
        sa.Column("document_type", sa.String(4), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("last_number", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("company_id", "document_type", "year", name="pk_document_numbers"),
        sa.CheckConstraint("document_type IN ('PO', 'GR')", name="document_type_allowed"),
        schema=SCHEMA,
    )

    op.create_table(
        "purchase_orders",
        uuid_col("id", server_default=sa.text("gen_random_uuid()")),
        uuid_col("company_id"),
        sa.Column("number", sa.String(20), nullable=False),
        uuid_col("partner_id"),
        sa.Column("supplier_name", sa.String(200), nullable=False),
        sa.Column("status", sa.String(20), server_default="draft", nullable=False),
        sa.Column("currency", sa.String(3), server_default="USD", nullable=False),
        sa.Column("order_date", sa.Date(), server_default=sa.func.current_date(), nullable=False),
        sa.Column("expected_date", sa.Date(), nullable=True),
        sa.Column("notes", sa.String(1000), nullable=True),
        sa.Column("total", sa.Numeric(14, 2), server_default=sa.text("0"), nullable=False),
        uuid_col("created_by"),
        uuid_col("approved_by", nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_purchase_orders"),
        sa.UniqueConstraint("company_id", "number", name="uq_purchase_orders_company_id_number"),
        sa.CheckConstraint(f"status IN ({STATUSES})", name="status_allowed"),
        sa.CheckConstraint("total >= 0", name="total_positive"),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_format"),
        schema=SCHEMA,
    )
    op.create_index("ix_purchase_orders_company_id_status", "purchase_orders", ["company_id", "status"], schema=SCHEMA)
    op.create_index("ix_purchase_orders_partner_id", "purchase_orders", ["partner_id"], schema=SCHEMA)

    op.create_table(
        "purchase_order_lines",
        uuid_col("id", server_default=sa.text("gen_random_uuid()")),
        uuid_col("company_id"),
        uuid_col("purchase_order_id"),
        sa.Column("line_no", sa.Integer(), nullable=False),
        sa.Column("description", sa.String(500), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 3), nullable=False),
        sa.Column("unit", sa.String(20), server_default="each", nullable=False),
        sa.Column("unit_price", sa.Numeric(14, 4), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), sa.Computed("round(quantity * unit_price, 2)", persisted=True), nullable=False),
        sa.Column("received_quantity", sa.Numeric(14, 3), server_default=sa.text("0"), nullable=False),
        uuid_col("product_id", nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_purchase_order_lines"),
        sa.ForeignKeyConstraint(["purchase_order_id"], [f"{SCHEMA}.purchase_orders.id"], ondelete="CASCADE",
                                name="fk_purchase_order_lines_purchase_order_id_purchase_orders"),
        sa.UniqueConstraint("purchase_order_id", "line_no", name="uq_purchase_order_lines_purchase_order_id_line_no"),
        sa.CheckConstraint("quantity > 0", name="quantity_positive"),
        sa.CheckConstraint("unit_price >= 0", name="unit_price_positive"),
        sa.CheckConstraint("received_quantity >= 0", name="received_positive"),
        schema=SCHEMA,
    )

    op.create_table(
        "goods_receipts",
        uuid_col("id", server_default=sa.text("gen_random_uuid()")),
        uuid_col("company_id"),
        sa.Column("number", sa.String(20), nullable=False),
        uuid_col("purchase_order_id"),
        sa.Column("received_date", sa.Date(), server_default=sa.func.current_date(), nullable=False),
        sa.Column("notes", sa.String(1000), nullable=True),
        uuid_col("created_by"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_goods_receipts"),
        sa.ForeignKeyConstraint(["purchase_order_id"], [f"{SCHEMA}.purchase_orders.id"],
                                name="fk_goods_receipts_purchase_order_id_purchase_orders"),
        sa.UniqueConstraint("company_id", "number", name="uq_goods_receipts_company_id_number"),
        schema=SCHEMA,
    )
    op.create_index("ix_goods_receipts_purchase_order_id", "goods_receipts", ["purchase_order_id"], schema=SCHEMA)

    op.create_table(
        "goods_receipt_lines",
        uuid_col("id", server_default=sa.text("gen_random_uuid()")),
        uuid_col("company_id"),
        uuid_col("goods_receipt_id"),
        uuid_col("purchase_order_line_id"),
        sa.Column("quantity", sa.Numeric(14, 3), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_goods_receipt_lines"),
        sa.ForeignKeyConstraint(["goods_receipt_id"], [f"{SCHEMA}.goods_receipts.id"], ondelete="CASCADE",
                                name="fk_goods_receipt_lines_goods_receipt_id_goods_receipts"),
        sa.ForeignKeyConstraint(["purchase_order_line_id"], [f"{SCHEMA}.purchase_order_lines.id"],
                                name="fk_goods_receipt_lines_po_line_id"),
        sa.CheckConstraint("quantity > 0", name="quantity_positive"),
        schema=SCHEMA,
    )
    op.create_index("ix_goods_receipt_lines_purchase_order_line_id", "goods_receipt_lines",
                    ["purchase_order_line_id"], schema=SCHEMA)

    # Next document number for the current company, e.g. PO-2026-0001. The upsert locks the counter row,
    # so two people creating POs at the same moment never get the same number.
    op.execute(f"""
        CREATE FUNCTION {SCHEMA}.next_number(doc_type text) RETURNS text
        LANGUAGE plpgsql AS $$
        DECLARE
            this_year integer := extract(year FROM current_date)::integer;
            n integer;
        BEGIN
            INSERT INTO {SCHEMA}.document_numbers (company_id, document_type, year, last_number)
            VALUES (tenancy.current_company_id(), doc_type, this_year, 1)
            ON CONFLICT (company_id, document_type, year)
                DO UPDATE SET last_number = {SCHEMA}.document_numbers.last_number + 1
            RETURNING last_number INTO n;
            RETURN doc_type || '-' || this_year || '-' || lpad(n::text, 4, '0');
        END
        $$
    """)

    # Keep each PO's total equal to the sum of its lines.
    op.execute(f"""
        CREATE FUNCTION {SCHEMA}.refresh_po_total() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE
            po uuid := COALESCE(NEW.purchase_order_id, OLD.purchase_order_id);
        BEGIN
            UPDATE {SCHEMA}.purchase_orders
               SET total = (SELECT COALESCE(sum(amount), 0) FROM {SCHEMA}.purchase_order_lines WHERE purchase_order_id = po),
                   updated_at = now()
             WHERE id = po;
            RETURN NULL;
        END
        $$
    """)
    op.execute(f"""
        CREATE TRIGGER purchase_order_lines_refresh_total
        AFTER INSERT OR UPDATE OF quantity, unit_price OR DELETE ON {SCHEMA}.purchase_order_lines
        FOR EACH ROW EXECUTE FUNCTION {SCHEMA}.refresh_po_total()
    """)

    # Keep each PO line's received quantity equal to the sum of the goods receipt lines for it.
    op.execute(f"""
        CREATE FUNCTION {SCHEMA}.refresh_received_quantity() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE
            line uuid := COALESCE(NEW.purchase_order_line_id, OLD.purchase_order_line_id);
        BEGIN
            UPDATE {SCHEMA}.purchase_order_lines
               SET received_quantity = (SELECT COALESCE(sum(quantity), 0) FROM {SCHEMA}.goods_receipt_lines
                                         WHERE purchase_order_line_id = line)
             WHERE id = line;
            RETURN NULL;
        END
        $$
    """)
    op.execute(f"""
        CREATE TRIGGER goods_receipt_lines_refresh_received
        AFTER INSERT OR UPDATE OF quantity OR DELETE ON {SCHEMA}.goods_receipt_lines
        FOR EACH ROW EXECUTE FUNCTION {SCHEMA}.refresh_received_quantity()
    """)

    # Row-level security: every table, only the current company's rows.
    for table in TABLES:
        op.execute(f"ALTER TABLE {SCHEMA}.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {SCHEMA}.{table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY {table}_all ON {SCHEMA}.{table} FOR ALL
                       USING (company_id = tenancy.current_company_id())
                       WITH CHECK (company_id = tenancy.current_company_id())""")


def downgrade() -> None:
    op.execute(f"DROP SCHEMA {SCHEMA} CASCADE")
