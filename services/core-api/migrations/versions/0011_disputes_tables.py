"""Disputes module: disputes between a buyer and a connected seller about an invoice, and their history.

A dispute belongs to two companies, so its row-level security rule is "visible if my company is the buyer or the
seller" (like a connection request). Each event records which company acted.

Revision ID: 0011
Revises: 0010
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

SCHEMA = "disputes"
STATUSES = "'open', 'proposed', 'resolved', 'withdrawn'"
REASONS = "'short_delivery', 'price', 'quality', 'wrong_item', 'other'"
EVENTS = "'raised', 'comment', 'proposal', 'accepted', 'declined', 'escalated', 'withdrawn'"
BOTH_SIDES = "buyer_company_id = tenancy.current_company_id() OR seller_company_id = tenancy.current_company_id()"


def uuid_col(name: str, **kwargs) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), nullable=kwargs.pop("nullable", False), **kwargs)


def upgrade() -> None:
    op.execute(f"CREATE SCHEMA {SCHEMA}")
    op.execute(f"GRANT USAGE ON SCHEMA {SCHEMA} TO core_app")
    op.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA {SCHEMA} GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO core_app")
    op.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA {SCHEMA} GRANT EXECUTE ON FUNCTIONS TO core_app")

    op.create_table(
        "document_numbers",
        uuid_col("company_id"),
        sa.Column("document_type", sa.String(4), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("last_number", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("company_id", "document_type", "year", name="pk_document_numbers"),
        sa.CheckConstraint("document_type IN ('DSP')", name="document_type_allowed"),
        schema=SCHEMA,
    )

    op.create_table(
        "disputes",
        uuid_col("id", server_default=sa.text("gen_random_uuid()")),
        sa.Column("number", sa.String(20), nullable=False),
        uuid_col("buyer_company_id"),
        uuid_col("seller_company_id"),
        sa.Column("buyer_name", sa.String(200), nullable=False),
        sa.Column("seller_name", sa.String(200), nullable=False),
        uuid_col("supplier_invoice_id"),
        sa.Column("supplier_invoice_number", sa.String(20), nullable=False),
        uuid_col("customer_invoice_id"),
        sa.Column("customer_invoice_number", sa.String(20), nullable=False),
        sa.Column("purchase_order_number", sa.String(20), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("invoice_total", sa.Numeric(14, 2), nullable=False),
        sa.Column("reason", sa.String(20), nullable=False),
        sa.Column("description", sa.String(2000), nullable=False),
        sa.Column("claimed_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("proposed_credit", sa.Numeric(14, 2), nullable=True),
        sa.Column("agreed_credit", sa.Numeric(14, 2), nullable=True),
        sa.Column("status", sa.String(20), server_default="open", nullable=False),
        sa.Column("escalated", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        uuid_col("raised_by"),
        sa.Column("raised_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_disputes"),
        sa.UniqueConstraint("buyer_company_id", "number", name="uq_disputes_buyer_company_id_number"),
        sa.CheckConstraint(f"status IN ({STATUSES})", name="status_allowed"),
        sa.CheckConstraint(f"reason IN ({REASONS})", name="reason_allowed"),
        sa.CheckConstraint("buyer_company_id <> seller_company_id", name="two_companies"),
        sa.CheckConstraint("claimed_amount > 0 AND claimed_amount <= invoice_total", name="claim_within_invoice"),
        sa.CheckConstraint("proposed_credit IS NULL OR (proposed_credit >= 0 AND proposed_credit <= invoice_total)",
                           name="proposal_within_invoice"),
        sa.CheckConstraint("(status = 'resolved') = (agreed_credit IS NOT NULL)", name="agreed_when_resolved"),
        schema=SCHEMA,
    )
    op.create_index("ix_disputes_buyer_company_id_status", "disputes", ["buyer_company_id", "status"], schema=SCHEMA)
    op.create_index("ix_disputes_seller_company_id_status", "disputes", ["seller_company_id", "status"], schema=SCHEMA)
    op.create_index("ix_disputes_supplier_invoice_id", "disputes", ["supplier_invoice_id"], schema=SCHEMA)
    op.create_index("ix_disputes_customer_invoice_id", "disputes", ["customer_invoice_id"], schema=SCHEMA)
    # At most one dispute in progress per invoice.
    op.execute(f"CREATE UNIQUE INDEX uq_disputes_one_active ON {SCHEMA}.disputes (supplier_invoice_id) "
               "WHERE status IN ('open', 'proposed')")

    op.create_table(
        "dispute_events",
        uuid_col("id", server_default=sa.text("gen_random_uuid()")),
        uuid_col("dispute_id"),
        uuid_col("company_id"),
        uuid_col("user_id"),
        sa.Column("user_name", sa.String(200), nullable=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=True),
        sa.Column("message", sa.String(2000), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_dispute_events"),
        sa.ForeignKeyConstraint(["dispute_id"], [f"{SCHEMA}.disputes.id"], ondelete="CASCADE",
                                name="fk_dispute_events_dispute_id_disputes"),
        sa.CheckConstraint(f"kind IN ({EVENTS})", name="kind_allowed"),
        schema=SCHEMA,
    )
    op.create_index("ix_dispute_events_dispute_id", "dispute_events", ["dispute_id"], schema=SCHEMA)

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

    for table in ("document_numbers", "disputes", "dispute_events"):
        op.execute(f"ALTER TABLE {SCHEMA}.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {SCHEMA}.{table} FORCE ROW LEVEL SECURITY")
    op.execute(f"""CREATE POLICY document_numbers_all ON {SCHEMA}.document_numbers FOR ALL
                   USING (company_id = tenancy.current_company_id())
                   WITH CHECK (company_id = tenancy.current_company_id())""")
    # Both companies see and change a dispute; only the buyer opens one.
    op.execute(f"CREATE POLICY disputes_read ON {SCHEMA}.disputes FOR SELECT USING ({BOTH_SIDES})")
    op.execute(f"""CREATE POLICY disputes_insert ON {SCHEMA}.disputes FOR INSERT
                   WITH CHECK (buyer_company_id = tenancy.current_company_id())""")
    op.execute(f"CREATE POLICY disputes_update ON {SCHEMA}.disputes FOR UPDATE USING ({BOTH_SIDES}) WITH CHECK ({BOTH_SIDES})")
    # Events: visible with their dispute; each company writes only events in its own name.
    op.execute(f"""CREATE POLICY dispute_events_read ON {SCHEMA}.dispute_events FOR SELECT
                   USING (EXISTS (SELECT 1 FROM {SCHEMA}.disputes d WHERE d.id = dispute_id))""")
    op.execute(f"""CREATE POLICY dispute_events_insert ON {SCHEMA}.dispute_events FOR INSERT
                   WITH CHECK (company_id = tenancy.current_company_id()
                               AND EXISTS (SELECT 1 FROM {SCHEMA}.disputes d WHERE d.id = dispute_id))""")
    op.execute(f"REVOKE UPDATE, DELETE ON {SCHEMA}.dispute_events FROM core_app")  # history is never rewritten


def downgrade() -> None:
    op.execute(f"DROP SCHEMA {SCHEMA} CASCADE")
