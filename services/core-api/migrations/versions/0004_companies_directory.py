"""Company directory: each company's public business card (SupplySense ID and name).

Other companies need to find a company to connect with, while row-level security hides companies.companies
from them. The directory holds only alias and name, is not filtered by company, can only be read by the app
account, and is kept in step with companies.companies by a trigger.

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "directory",
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("alias", sa.String(63), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("company_id", name="pk_directory"),
        sa.UniqueConstraint("alias", name="uq_directory_alias"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.companies.id"], ondelete="CASCADE",
                                name="fk_directory_company_id_companies"),
        schema="companies",
    )
    # Read only for the app: the trigger below is the only writer.
    op.execute("REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON companies.directory FROM core_app")

    # SECURITY DEFINER: runs as the table owner (core_owner), so it can write the directory when the
    # app account creates or changes a company. A fixed search_path keeps it from being tricked by
    # objects with the same names elsewhere.
    op.execute("""
        CREATE FUNCTION companies.sync_directory() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, companies AS $$
        BEGIN
            IF NEW.status = 'active' THEN
                INSERT INTO companies.directory (company_id, alias, name, updated_at)
                VALUES (NEW.id, NEW.alias, NEW.name, now())
                ON CONFLICT (company_id) DO UPDATE
                    SET alias = EXCLUDED.alias, name = EXCLUDED.name, updated_at = now();
            ELSE
                DELETE FROM companies.directory WHERE company_id = NEW.id;  -- suspended: not findable
            END IF;
            RETURN NEW;
        END
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION companies.sync_directory() FROM PUBLIC")
    op.execute("""
        CREATE TRIGGER companies_sync_directory
        AFTER INSERT OR UPDATE OF alias, name, status ON companies.companies
        FOR EACH ROW EXECUTE FUNCTION companies.sync_directory()
    """)

    # Fill the directory with the companies that already exist. FORCE row-level security also applies to
    # the owner, so it is lifted for this one statement inside the migration's transaction.
    op.execute("ALTER TABLE companies.companies NO FORCE ROW LEVEL SECURITY")
    op.execute("""
        INSERT INTO companies.directory (company_id, alias, name)
        SELECT id, alias, name FROM companies.companies WHERE status = 'active'
    """)
    op.execute("ALTER TABLE companies.companies FORCE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.execute("DROP TRIGGER companies_sync_directory ON companies.companies")
    op.execute("DROP FUNCTION companies.sync_directory()")
    op.drop_table("directory", schema="companies")
