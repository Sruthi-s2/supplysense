"""Create the companies module's schema and give the app account access to it.

Revision ID: 0001
Revises:
"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA companies")
    # The running API (core_app) may use the schema and read and write rows in its tables,
    # but may not create, change or drop tables.
    op.execute("GRANT USAGE ON SCHEMA companies TO core_app")
    # Applies to every table and sequence the owner creates in this schema from now on.
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA companies GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO core_app")
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA companies GRANT USAGE, SELECT ON SEQUENCES TO core_app")


def downgrade() -> None:
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA companies REVOKE ALL ON SEQUENCES FROM core_app")
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA companies REVOKE ALL ON TABLES FROM core_app")
    op.execute("DROP SCHEMA companies")
