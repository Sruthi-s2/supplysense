"""Row-level security for the companies module (ADR 0003).

Every request tells the database who is asking, for this transaction only:
    app.company_id  the company the request acts for (empty before a company is chosen)
    app.user_id     the signed-in person (the Keycloak user id)
The policies below then decide which rows that request may see and change.

Revision ID: 0003
Revises: 0002
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

TABLES = ["companies", "users", "memberships", "role_settings"]

POLICIES = [
    # memberships: the current company's memberships, plus the person's own (so /me can list all their companies).
    # Changes are allowed only inside the current company.
    """CREATE POLICY memberships_read ON companies.memberships FOR SELECT
           USING (company_id = tenancy.current_company_id() OR user_id = tenancy.current_user_id())""",
    """CREATE POLICY memberships_insert ON companies.memberships FOR INSERT
           WITH CHECK (company_id = tenancy.current_company_id())""",
    """CREATE POLICY memberships_update ON companies.memberships FOR UPDATE
           USING (company_id = tenancy.current_company_id())
           WITH CHECK (company_id = tenancy.current_company_id())""",
    """CREATE POLICY memberships_delete ON companies.memberships FOR DELETE
           USING (company_id = tenancy.current_company_id())""",

    # companies: the current company, plus every company the person belongs to (not removed).
    # A new company is created by setting app.company_id to its new id first (used by onboarding).
    """CREATE POLICY companies_read ON companies.companies FOR SELECT
           USING (id = tenancy.current_company_id()
                  OR EXISTS (SELECT 1 FROM companies.memberships m
                             WHERE m.company_id = companies.id
                               AND m.user_id = tenancy.current_user_id()
                               AND m.status <> 'removed'))""",
    """CREATE POLICY companies_insert ON companies.companies FOR INSERT
           WITH CHECK (id = tenancy.current_company_id())""",
    """CREATE POLICY companies_update ON companies.companies FOR UPDATE
           USING (id = tenancy.current_company_id())
           WITH CHECK (id = tenancy.current_company_id())""",

    # users: the person themself, plus members of the current company.
    # Anyone may be added (a person is invited before they first sign in); only the person may edit their profile.
    """CREATE POLICY users_read ON companies.users FOR SELECT
           USING (id = tenancy.current_user_id()
                  OR EXISTS (SELECT 1 FROM companies.memberships m
                             WHERE m.user_id = users.id
                               AND m.company_id = tenancy.current_company_id()))""",
    """CREATE POLICY users_insert ON companies.users FOR INSERT WITH CHECK (true)""",
    """CREATE POLICY users_update ON companies.users FOR UPDATE
           USING (id = tenancy.current_user_id())
           WITH CHECK (id = tenancy.current_user_id())""",

    # role_settings: only the current company, no exceptions.
    """CREATE POLICY role_settings_all ON companies.role_settings FOR ALL
           USING (company_id = tenancy.current_company_id())
           WITH CHECK (company_id = tenancy.current_company_id())""",
]


def upgrade() -> None:
    # Small helper functions every module's policies can use. NULLIF turns "not set" ('') into NULL,
    # and NULL never equals anything, so a request with no context sees nothing.
    op.execute("CREATE SCHEMA tenancy")
    op.execute("GRANT USAGE ON SCHEMA tenancy TO core_app")
    op.execute("""
        CREATE FUNCTION tenancy.current_company_id() RETURNS uuid
        LANGUAGE sql STABLE AS $$ SELECT NULLIF(current_setting('app.company_id', true), '')::uuid $$
    """)
    op.execute("""
        CREATE FUNCTION tenancy.current_user_id() RETURNS uuid
        LANGUAGE sql STABLE AS $$ SELECT NULLIF(current_setting('app.user_id', true), '')::uuid $$
    """)

    for table in TABLES:
        op.execute(f"ALTER TABLE companies.{table} ENABLE ROW LEVEL SECURITY")
        # FORCE: the rules apply to the table owner too, not only to core_app.
        op.execute(f"ALTER TABLE companies.{table} FORCE ROW LEVEL SECURITY")

    for policy in POLICIES:
        op.execute(policy)


def downgrade() -> None:
    for table in TABLES:
        for name in ("read", "insert", "update", "delete", "all"):
            op.execute(f"DROP POLICY IF EXISTS {table}_{name} ON companies.{table}")
        op.execute(f"ALTER TABLE companies.{table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE companies.{table} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP SCHEMA tenancy CASCADE")
