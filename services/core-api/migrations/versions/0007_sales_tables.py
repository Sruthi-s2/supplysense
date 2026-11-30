"""Sales module: sales orders, their lines, customer invoices, document numbers, triggers and row-level security.

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

SCHEMA = "sales"
TABLES = ["document_numbers", "sales_orders", "sales_order_lines", "customer_invoices", "customer_invoice_lines"]
ORDER_STATUSES = "'new', 'accepted', 'rejected', 'shipped', 'invoiced', 'cancelled'"
INVOICE_STATUSES = "'draft', 'issued', 'cancelled'"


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
        sa.CheckConstraint("document_type IN ('SO', 'INV')", name="document_type_allowed"),
        schema=SCHEMA,
    )

    op.create_table(
        "sales_orders",
        uuid_col("id", server_default=sa.text("gen_random_uuid()")),
        uuid_col("company_id"),
        sa.Column("number", sa.String(20), nullable=False),
        uuid_col("partner_id"),
        sa.Column("customer_name", sa.String(200), nullable=False),
        sa.Column("customer_reference", sa.String(50), nullable=True),
        sa.Column("status", sa.String(20), server_default="new", nullable=False),
        sa.Column("currency", sa.String(3), server_default="USD", nullable=False),
        sa.Column("order_date", sa.Date(), server_default=sa.func.current_date(), nullable=False),
        sa.Column("requested_date", sa.Date(), nullable=True),
        sa.Column("notes", sa.String(1000), nullable=True),
        sa.Column("total", sa.Numeric(14, 2), server_default=sa.text("0"), nullable=False),
        uuid_col("source_company_id", nullable=True),
        uuid_col("source_purchase_order_id", nullable=True),
        uuid_col("created_by", nullable=True),
        uuid_col("decided_by", nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.String(500), nullable=True),
        sa.Column("shipped_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_sales_orders"),
        sa.UniqueConstraint("company_id", "number", name="uq_sales_orders_company_id_number"),
        sa.UniqueConstraint("company_id", "source_purchase_order_id",
                            name="uq_sales_orders_company_id_source_purchase_order_id"),
        sa.CheckConstraint(f"status IN ({ORDER_STATUSES})", name="status_allowed"),
        sa.CheckConstraint("total >= 0", name="total_positive"),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_format"),
        sa.CheckConstraint("(source_company_id IS NULL) = (source_purchase_order_id IS NULL)", name="source_complete"),
        sa.CheckConstraint("source_company_id IS NULL OR source_company_id <> company_id", name="source_not_self"),
        sa.CheckConstraint("created_by IS NOT NULL OR source_purchase_order_id IS NOT NULL", name="has_origin"),
        schema=SCHEMA,
    )
    op.create_index("ix_sales_orders_company_id_status", "sales_orders", ["company_id", "status"], schema=SCHEMA)
    op.create_index("ix_sales_orders_partner_id", "sales_orders", ["partner_id"], schema=SCHEMA)

    op.create_table(
        "sales_order_lines",
        uuid_col("id", server_default=sa.text("gen_random_uuid()")),
        uuid_col("company_id"),
        uuid_col("sales_order_id"),
        sa.Column("line_no", sa.Integer(), nullable=False),
        sa.Column("description", sa.String(500), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 3), nullable=False),
        sa.Column("unit", sa.String(20), server_default="each", nullable=False),
        sa.Column("unit_price", sa.Numeric(14, 4), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), sa.Computed("round(quantity * unit_price, 2)", persisted=True), nullable=False),
        uuid_col("source_line_id", nullable=True),
        uuid_col("product_id", nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_sales_order_lines"),
        sa.ForeignKeyConstraint(["sales_order_id"], [f"{SCHEMA}.sales_orders.id"], ondelete="CASCADE",
                                name="fk_sales_order_lines_sales_order_id_sales_orders"),
        sa.UniqueConstraint("sales_order_id", "line_no", name="uq_sales_order_lines_sales_order_id_line_no"),
        sa.CheckConstraint("quantity > 0", name="quantity_positive"),
        sa.CheckConstraint("unit_price >= 0", name="unit_price_positive"),
        schema=SCHEMA,
    )

    op.create_table(
        "customer_invoices",
        uuid_col("id", server_default=sa.text("gen_random_uuid()")),
        uuid_col("company_id"),
        sa.Column("number", sa.String(20), nullable=False),
        uuid_col("sales_order_id"),
        uuid_col("partner_id"),
        sa.Column("customer_name", sa.String(200), nullable=False),
        sa.Column("customer_reference", sa.String(50), nullable=True),
        sa.Column("status", sa.String(20), server_default="draft", nullable=False),
        sa.Column("currency", sa.String(3), server_default="USD", nullable=False),
        sa.Column("invoice_date", sa.Date(), server_default=sa.func.current_date(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("notes", sa.String(1000), nullable=True),
        sa.Column("total", sa.Numeric(14, 2), server_default=sa.text("0"), nullable=False),
        uuid_col("created_by"),
        uuid_col("issued_by", nullable=True),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_customer_invoices"),
        sa.ForeignKeyConstraint(["sales_order_id"], [f"{SCHEMA}.sales_orders.id"],
                                name="fk_customer_invoices_sales_order_id_sales_orders"),
        sa.UniqueConstraint("company_id", "number", name="uq_customer_invoices_company_id_number"),
        sa.CheckConstraint(f"status IN ({INVOICE_STATUSES})", name="status_allowed"),
        sa.CheckConstraint("total >= 0", name="total_positive"),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_format"),
        sa.CheckConstraint("due_date >= invoice_date", name="due_after_invoice"),
        schema=SCHEMA,
    )
    op.create_index("ix_customer_invoices_company_id_status", "customer_invoices", ["company_id", "status"],
                    schema=SCHEMA)
    op.create_index("ix_customer_invoices_sales_order_id", "customer_invoices", ["sales_order_id"], schema=SCHEMA)

    op.create_table(
        "customer_invoice_lines",
        uuid_col("id", server_default=sa.text("gen_random_uuid()")),
        uuid_col("company_id"),
        uuid_col("invoice_id"),
        sa.Column("line_no", sa.Integer(), nullable=False),
        uuid_col("sales_order_line_id", nullable=True),
        sa.Column("description", sa.String(500), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 3), nullable=False),
        sa.Column("unit", sa.String(20), server_default="each", nullable=False),
        sa.Column("unit_price", sa.Numeric(14, 4), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), sa.Computed("round(quantity * unit_price, 2)", persisted=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_customer_invoice_lines"),
        sa.ForeignKeyConstraint(["invoice_id"], [f"{SCHEMA}.customer_invoices.id"], ondelete="CASCADE",
                                name="fk_customer_invoice_lines_invoice_id_customer_invoices"),
        sa.ForeignKeyConstraint(["sales_order_line_id"], [f"{SCHEMA}.sales_order_lines.id"],
                                name="fk_customer_invoice_lines_so_line_id"),
        sa.UniqueConstraint("invoice_id", "line_no", name="uq_customer_invoice_lines_invoice_id_line_no"),
        sa.CheckConstraint("quantity > 0", name="quantity_positive"),
        sa.CheckConstraint("unit_price >= 0", name="unit_price_positive"),
        schema=SCHEMA,
    )

    # Next document number for the current company, e.g. SO-2026-0001 or INV-2026-0001 (same idea as purchasing).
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

    # Keep each order's and each invoice's total equal to the sum of its lines.
    for parent, lines, key in (("sales_orders", "sales_order_lines", "sales_order_id"),
                               ("customer_invoices", "customer_invoice_lines", "invoice_id")):
        op.execute(f"""
            CREATE FUNCTION {SCHEMA}.refresh_{parent}_total() RETURNS trigger
            LANGUAGE plpgsql AS $$
            DECLARE
                parent_id uuid := COALESCE(NEW.{key}, OLD.{key});
            BEGIN
                UPDATE {SCHEMA}.{parent}
                   SET total = (SELECT COALESCE(sum(amount), 0) FROM {SCHEMA}.{lines} WHERE {key} = parent_id),
                       updated_at = now()
                 WHERE id = parent_id;
                RETURN NULL;
            END
            $$
        """)
        op.execute(f"""
            CREATE TRIGGER {lines}_refresh_total
            AFTER INSERT OR UPDATE OF quantity, unit_price OR DELETE ON {SCHEMA}.{lines}
            FOR EACH ROW EXECUTE FUNCTION {SCHEMA}.refresh_{parent}_total()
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
