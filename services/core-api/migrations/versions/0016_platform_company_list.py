"""Platform admins' company list: every company, including suspended ones.

Row-level security hides companies.companies from the app account, and the directory drops suspended companies on
purpose (so other companies cannot find them). The platform admin still needs to see them to reactivate them. This
function returns only the business card and status of every company (no business data); the API calls it only for
platform admins.

Revision ID: 0016
Revises: 0015
"""

from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The function runs as the table owner (SECURITY DEFINER). Row-level security is forced for the owner too, so a
    # read-only policy lets only the owner account read every company; the app account (core_app) is unaffected.
    op.execute("""CREATE POLICY companies_platform_list ON companies.companies FOR SELECT TO core_owner
                  USING (true)""")
    op.execute("""
        CREATE FUNCTION companies.platform_company_list()
        RETURNS TABLE (id uuid, alias varchar, name varchar, status varchar)
        LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = pg_catalog, companies
        AS $$ SELECT id, alias, name, status FROM companies.companies ORDER BY name $$
    """)
    op.execute("REVOKE ALL ON FUNCTION companies.platform_company_list() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION companies.platform_company_list() TO core_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION companies.platform_company_list()")
    op.execute("DROP POLICY companies_platform_list ON companies.companies")
