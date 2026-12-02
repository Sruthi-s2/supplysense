"""Cloud AI switch, two levels: the platform admin makes a cloud model available; each company owner opts in.

platform_settings holds platform-wide switches (no company data, so no row-level security; only the API's
platform-admin endpoints change it). companies.cloud_ai_opt_in is the company owner's choice (off by default).

Revision ID: 0015
Revises: 0014
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "platform_settings",
        sa.Column("key", sa.String(100), nullable=False),
        sa.Column("value", postgresql.JSONB(), nullable=False),
        sa.Column("updated_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("key", name="pk_platform_settings"),
        schema="companies",
    )
    op.execute("GRANT SELECT, INSERT, UPDATE ON companies.platform_settings TO core_app")
    op.add_column("companies", sa.Column("cloud_ai_opt_in", sa.Boolean(), server_default=sa.text("false"),
                                         nullable=False), schema="companies")


def downgrade() -> None:
    op.drop_column("companies", "cloud_ai_opt_in", schema="companies")
    op.drop_table("platform_settings", schema="companies")
