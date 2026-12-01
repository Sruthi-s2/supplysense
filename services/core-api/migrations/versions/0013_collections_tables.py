"""Collections module: payment reminders sent for customer invoices, with row-level security.

Revision ID: 0013
Revises: 0012
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

SCHEMA = "collections"
STAGES = "'before_due', 'due', 'overdue_7', 'overdue_14', 'overdue_30'"
DELIVERIES = "'email', 'no_email', 'not_sent'"


def uuid_col(name: str, **kwargs) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), nullable=kwargs.pop("nullable", False), **kwargs)


def upgrade() -> None:
    op.execute(f"CREATE SCHEMA {SCHEMA}")
    op.execute(f"GRANT USAGE ON SCHEMA {SCHEMA} TO core_app")
    op.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA {SCHEMA} GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO core_app")

    op.create_table(
        "reminders",
        uuid_col("id", server_default=sa.text("gen_random_uuid()")),
        uuid_col("company_id"),
        uuid_col("invoice_id"),
        sa.Column("invoice_number", sa.String(20), nullable=False),
        uuid_col("partner_id"),
        sa.Column("customer_name", sa.String(200), nullable=False),
        sa.Column("stage", sa.String(20), nullable=False),
        sa.Column("days_from_due", sa.Integer(), nullable=False),
        sa.Column("amount_due", sa.Numeric(14, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("delivery", sa.String(20), nullable=False),
        sa.Column("sent_to", sa.String(320), nullable=True),
        sa.Column("subject", sa.String(300), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        uuid_col("created_by", nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_reminders"),
        sa.UniqueConstraint("invoice_id", "stage", name="uq_reminders_invoice_id_stage"),
        sa.CheckConstraint(f"stage IN ({STAGES})", name="stage_allowed"),
        sa.CheckConstraint(f"delivery IN ({DELIVERIES})", name="delivery_allowed"),
        sa.CheckConstraint("amount_due > 0", name="amount_positive"),
        schema=SCHEMA,
    )
    op.create_index("ix_reminders_company_id_created_at", "reminders", ["company_id", "created_at"], schema=SCHEMA)

    op.execute(f"ALTER TABLE {SCHEMA}.reminders ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {SCHEMA}.reminders FORCE ROW LEVEL SECURITY")
    op.execute(f"""CREATE POLICY reminders_all ON {SCHEMA}.reminders FOR ALL
                   USING (company_id = tenancy.current_company_id())
                   WITH CHECK (company_id = tenancy.current_company_id())""")
    op.execute(f"REVOKE UPDATE, DELETE ON {SCHEMA}.reminders FROM core_app")  # a sent reminder is a record


def downgrade() -> None:
    op.execute(f"DROP SCHEMA {SCHEMA} CASCADE")
