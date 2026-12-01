"""Payables module: supplier invoices, their lines with the three-way match result, numbers and row-level security.

Revision ID: 0009
Revises: 0008
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

SCHEMA = "payables"
TABLES = ["document_numbers", "supplier_invoices", "supplier_invoice_lines"]
STATUSES = "'received', 'matched', 'exception', 'approved', 'paid', 'rejected', 'cancelled'"
MATCH_STATUSES = "'matched', 'not_received', 'price_over', 'not_on_po'"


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
        sa.CheckConstraint("document_type IN ('SI')", name="document_type_allowed"),
        schema=SCHEMA,
    )

    op.create_table(
        "supplier_invoices",
        uuid_col("id", server_default=sa.text("gen_random_uuid()")),
        uuid_col("company_id"),
        sa.Column("number", sa.String(20), nullable=False),
        sa.Column("supplier_invoice_number", sa.String(50), nullable=False),
        uuid_col("partner_id"),
        sa.Column("supplier_name", sa.String(200), nullable=False),
        uuid_col("purchase_order_id"),
        sa.Column("purchase_order_number", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), server_default="received", nullable=False),
        sa.Column("currency", sa.String(3), server_default="USD", nullable=False),
        sa.Column("invoice_date", sa.Date(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("notes", sa.String(1000), nullable=True),
        sa.Column("invoice_total", sa.Numeric(14, 2), server_default=sa.text("0"), nullable=False),
        sa.Column("payable_total", sa.Numeric(14, 2), server_default=sa.text("0"), nullable=False),
        sa.Column("matched_at", sa.DateTime(timezone=True), nullable=True),
        uuid_col("source_company_id", nullable=True),
        uuid_col("source_invoice_id", nullable=True),
        uuid_col("created_by", nullable=True),
        uuid_col("approved_by", nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        uuid_col("paid_by", nullable=True),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("paid_amount", sa.Numeric(14, 2), nullable=True),
        sa.Column("rejection_reason", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_supplier_invoices"),
        sa.UniqueConstraint("company_id", "number", name="uq_supplier_invoices_company_id_number"),
        sa.UniqueConstraint("company_id", "partner_id", "supplier_invoice_number",
                            name="uq_supplier_invoices_supplier_number"),
        sa.UniqueConstraint("company_id", "source_invoice_id", name="uq_supplier_invoices_company_id_source_invoice_id"),
        sa.CheckConstraint(f"status IN ({STATUSES})", name="status_allowed"),
        sa.CheckConstraint("invoice_total >= 0 AND payable_total >= 0", name="totals_positive"),
        sa.CheckConstraint("payable_total <= invoice_total", name="pay_at_most_invoiced"),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_format"),
        sa.CheckConstraint("due_date >= invoice_date", name="due_after_invoice"),
        sa.CheckConstraint("(source_company_id IS NULL) = (source_invoice_id IS NULL)", name="source_complete"),
        sa.CheckConstraint("created_by IS NOT NULL OR source_invoice_id IS NOT NULL", name="has_origin"),
        schema=SCHEMA,
    )
    op.create_index("ix_supplier_invoices_company_id_status", "supplier_invoices", ["company_id", "status"],
                    schema=SCHEMA)
    op.create_index("ix_supplier_invoices_purchase_order_id", "supplier_invoices", ["purchase_order_id"],
                    schema=SCHEMA)

    op.create_table(
        "supplier_invoice_lines",
        uuid_col("id", server_default=sa.text("gen_random_uuid()")),
        uuid_col("company_id"),
        uuid_col("invoice_id"),
        sa.Column("line_no", sa.Integer(), nullable=False),
        uuid_col("purchase_order_line_id", nullable=True),
        sa.Column("description", sa.String(500), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 3), nullable=False),
        sa.Column("unit", sa.String(20), server_default="each", nullable=False),
        sa.Column("unit_price", sa.Numeric(14, 4), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), sa.Computed("round(quantity * unit_price, 2)", persisted=True), nullable=False),
        sa.Column("po_unit_price", sa.Numeric(14, 4), nullable=True),
        sa.Column("matched_quantity", sa.Numeric(14, 3), server_default=sa.text("0"), nullable=False),
        sa.Column("payable_amount", sa.Numeric(14, 2), server_default=sa.text("0"), nullable=False),
        sa.Column("match_status", sa.String(20), nullable=True),
        sa.Column("match_note", sa.String(300), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_supplier_invoice_lines"),
        sa.ForeignKeyConstraint(["invoice_id"], [f"{SCHEMA}.supplier_invoices.id"], ondelete="CASCADE",
                                name="fk_supplier_invoice_lines_invoice_id_supplier_invoices"),
        sa.UniqueConstraint("invoice_id", "line_no", name="uq_supplier_invoice_lines_invoice_id_line_no"),
        sa.CheckConstraint("quantity > 0", name="quantity_positive"),
        sa.CheckConstraint("unit_price >= 0", name="unit_price_positive"),
        sa.CheckConstraint("matched_quantity >= 0 AND matched_quantity <= quantity", name="matched_within_invoiced"),
        sa.CheckConstraint("payable_amount >= 0", name="payable_positive"),
        sa.CheckConstraint(f"match_status IS NULL OR match_status IN ({MATCH_STATUSES})", name="match_status_allowed"),
        schema=SCHEMA,
    )
    op.create_index("ix_supplier_invoice_lines_purchase_order_line_id", "supplier_invoice_lines",
                    ["purchase_order_line_id"], schema=SCHEMA)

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

    # Keep each invoice's two totals equal to the sums of its lines: what was billed, and what may be paid.
    op.execute(f"""
        CREATE FUNCTION {SCHEMA}.refresh_invoice_totals() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE
            parent_id uuid := COALESCE(NEW.invoice_id, OLD.invoice_id);
        BEGIN
            UPDATE {SCHEMA}.supplier_invoices
               SET invoice_total = (SELECT COALESCE(sum(amount), 0) FROM {SCHEMA}.supplier_invoice_lines
                                     WHERE invoice_id = parent_id),
                   payable_total = (SELECT COALESCE(sum(payable_amount), 0) FROM {SCHEMA}.supplier_invoice_lines
                                     WHERE invoice_id = parent_id),
                   updated_at = now()
             WHERE id = parent_id;
            RETURN NULL;
        END
        $$
    """)
    op.execute(f"""
        CREATE TRIGGER supplier_invoice_lines_refresh_totals
        AFTER INSERT OR UPDATE OF quantity, unit_price, payable_amount OR DELETE ON {SCHEMA}.supplier_invoice_lines
        FOR EACH ROW EXECUTE FUNCTION {SCHEMA}.refresh_invoice_totals()
    """)

    for table in TABLES:
        op.execute(f"ALTER TABLE {SCHEMA}.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {SCHEMA}.{table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY {table}_all ON {SCHEMA}.{table} FOR ALL
                       USING (company_id = tenancy.current_company_id())
                       WITH CHECK (company_id = tenancy.current_company_id())""")


def downgrade() -> None:
    op.execute(f"DROP SCHEMA {SCHEMA} CASCADE")
