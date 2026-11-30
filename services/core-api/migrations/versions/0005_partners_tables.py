"""Partners module: its schema, the partners and connection_requests tables, and row-level security.

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

SCHEMA = "partners"

POLICIES = [
    # partners: a company sees and changes only its own partner records.
    """CREATE POLICY partners_all ON partners.partners FOR ALL
           USING (company_id = tenancy.current_company_id())
           WITH CHECK (company_id = tenancy.current_company_id())""",
    # connection_requests belong to two companies: both may see a request; only the sender creates it;
    # either side may change it (the receiver accepts or declines, the sender cancels).
    """CREATE POLICY connection_requests_read ON partners.connection_requests FOR SELECT
           USING (from_company_id = tenancy.current_company_id() OR to_company_id = tenancy.current_company_id())""",
    """CREATE POLICY connection_requests_insert ON partners.connection_requests FOR INSERT
           WITH CHECK (from_company_id = tenancy.current_company_id())""",
    """CREATE POLICY connection_requests_update ON partners.connection_requests FOR UPDATE
           USING (from_company_id = tenancy.current_company_id() OR to_company_id = tenancy.current_company_id())
           WITH CHECK (from_company_id = tenancy.current_company_id() OR to_company_id = tenancy.current_company_id())""",
]


def timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    op.execute(f"CREATE SCHEMA {SCHEMA}")
    op.execute(f"GRANT USAGE ON SCHEMA {SCHEMA} TO core_app")
    op.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA {SCHEMA} GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO core_app")
    op.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA {SCHEMA} GRANT USAGE, SELECT ON SEQUENCES TO core_app")

    op.create_table(
        "partners",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("is_customer", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("is_supplier", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("connection_status", sa.String(20), server_default="offline", nullable=False),
        sa.Column("linked_company_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("contact_email", sa.String(320), nullable=True),
        sa.Column("currency", sa.String(3), server_default="USD", nullable=False),
        sa.Column("payment_terms_days", sa.Integer(), server_default=sa.text("30"), nullable=False),
        sa.Column("credit_limit", sa.Numeric(14, 2), nullable=True),
        sa.Column("status", sa.String(20), server_default="active", nullable=False),
        *timestamps(),
        sa.PrimaryKeyConstraint("id", name="pk_partners"),
        sa.UniqueConstraint("company_id", "name", name="uq_partners_company_id_name"),
        sa.UniqueConstraint("company_id", "linked_company_id", name="uq_partners_company_id_linked_company_id"),
        # Short names: the naming convention adds the "ck_partners_" prefix.
        sa.CheckConstraint("is_customer OR is_supplier", name="customer_or_supplier"),
        sa.CheckConstraint("connection_status IN ('offline', 'invited', 'connected')", name="connection_status_allowed"),
        sa.CheckConstraint("(connection_status = 'offline') = (linked_company_id IS NULL)", name="link_matches_status"),
        sa.CheckConstraint("linked_company_id IS NULL OR linked_company_id <> company_id", name="not_self"),
        sa.CheckConstraint("status IN ('active', 'archived')", name="status_allowed"),
        sa.CheckConstraint("payment_terms_days BETWEEN 0 AND 365", name="payment_terms_range"),
        sa.CheckConstraint("credit_limit IS NULL OR credit_limit >= 0", name="credit_limit_positive"),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_format"),
        schema=SCHEMA,
    )
    op.create_index("ix_partners_company_id", "partners", ["company_id"], schema=SCHEMA)

    op.create_table(
        "connection_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("from_company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("to_company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("from_partner_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("as_customer", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("as_supplier", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("status", sa.String(20), server_default="pending", nullable=False),
        sa.Column("message", sa.String(500), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("responded_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_connection_requests"),
        sa.ForeignKeyConstraint(["from_partner_id"], [f"{SCHEMA}.partners.id"], ondelete="CASCADE",
                                name="fk_connection_requests_from_partner_id_partners"),
        sa.CheckConstraint("from_company_id <> to_company_id", name="not_self"),
        sa.CheckConstraint("as_customer OR as_supplier", name="customer_or_supplier"),
        sa.CheckConstraint("status IN ('pending', 'accepted', 'declined', 'cancelled')", name="status_allowed"),
        schema=SCHEMA,
    )
    op.create_index("uq_connection_requests_pending_pair", "connection_requests",
                    ["from_company_id", "to_company_id"], unique=True,
                    postgresql_where=sa.text("status = 'pending'"), schema=SCHEMA)
    op.create_index("ix_connection_requests_to_company_id", "connection_requests", ["to_company_id"], schema=SCHEMA)

    for table in ("partners", "connection_requests"):
        op.execute(f"ALTER TABLE {SCHEMA}.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {SCHEMA}.{table} FORCE ROW LEVEL SECURITY")
    for policy in POLICIES:
        op.execute(policy)


def downgrade() -> None:
    op.execute(f"DROP SCHEMA {SCHEMA} CASCADE")
