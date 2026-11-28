"""Create the companies module's tables: companies, users, memberships, role_settings.

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

SCHEMA = "companies"
ROLES = "'owner', 'admin', 'ar', 'ap', 'buyer', 'sales', 'viewer'"

# Check constraints are given short names ("role_allowed"); the naming convention in
# app/shared/models.py turns them into full names such as "ck_memberships_role_allowed".


def timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "companies",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("keycloak_org_id", sa.String(64), nullable=False),
        sa.Column("alias", sa.String(63), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("status", sa.String(20), server_default="active", nullable=False),
        *timestamps(),
        sa.PrimaryKeyConstraint("id", name="pk_companies"),
        sa.UniqueConstraint("keycloak_org_id", name="uq_companies_keycloak_org_id"),
        sa.UniqueConstraint("alias", name="uq_companies_alias"),
        sa.CheckConstraint("status IN ('active', 'suspended')", name="status_allowed"),
        sa.CheckConstraint("alias ~ '^[a-z0-9]+(-[a-z0-9]+)*$'", name="alias_format"),
        schema=SCHEMA,
    )

    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),  # Keycloak user id ("sub")
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("display_name", sa.String(200), nullable=False),
        *timestamps(),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("email", name="uq_users_email"),
        schema=SCHEMA,
    )

    op.create_table(
        "memberships",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), server_default="active", nullable=False),
        *timestamps(),
        sa.PrimaryKeyConstraint("id", name="pk_memberships"),
        sa.ForeignKeyConstraint(["company_id"], [f"{SCHEMA}.companies.id"], ondelete="CASCADE",
                                name="fk_memberships_company_id_companies"),
        sa.ForeignKeyConstraint(["user_id"], [f"{SCHEMA}.users.id"], ondelete="CASCADE",
                                name="fk_memberships_user_id_users"),
        sa.UniqueConstraint("company_id", "user_id", "role", name="uq_memberships_company_id_user_id_role"),
        sa.CheckConstraint(f"role IN ({ROLES})", name="role_allowed"),
        sa.CheckConstraint("status IN ('active', 'invited', 'removed')", name="status_allowed"),
        schema=SCHEMA,
    )
    op.create_index("ix_memberships_user_id", "memberships", ["user_id"], schema=SCHEMA)

    op.create_table(
        "role_settings",
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("setting", sa.String(100), nullable=False),
        sa.Column("value", postgresql.JSONB(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("company_id", "role", "setting", name="pk_role_settings"),
        sa.ForeignKeyConstraint(["company_id"], [f"{SCHEMA}.companies.id"], ondelete="CASCADE",
                                name="fk_role_settings_company_id_companies"),
        sa.CheckConstraint(f"role IN ({ROLES})", name="role_allowed"),
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_table("role_settings", schema=SCHEMA)
    op.drop_index("ix_memberships_user_id", table_name="memberships", schema=SCHEMA)
    op.drop_table("memberships", schema=SCHEMA)
    op.drop_table("users", schema=SCHEMA)
    op.drop_table("companies", schema=SCHEMA)
