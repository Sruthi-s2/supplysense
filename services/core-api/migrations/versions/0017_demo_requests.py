"""Demo requests from the public website, and the platform admin's right to read them.

SupplySense has no self sign-up: a business asks for a demo on the landing page, the platform team talks to them, and
a platform admin then onboards the company (its Keycloak organization, the company here, the owner's invitation).

Anyone may add a request (the public form), but only a platform admin may read or change them. The API marks a
platform admin's transaction with app.platform_admin = 'on' (after checking the token); without it no row is visible.

Revision ID: 0017
Revises: 0016
"""

from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION tenancy.is_platform_admin() RETURNS boolean
        LANGUAGE sql STABLE AS $$ SELECT coalesce(current_setting('app.platform_admin', true), '') = 'on' $$
    """)
    op.execute("""
        CREATE TABLE companies.demo_requests (
            id uuid NOT NULL,
            name varchar(200) NOT NULL,
            email varchar(320) NOT NULL,
            company_name varchar(200) NOT NULL,
            job_title varchar(200),
            team_size varchar(20),
            message varchar(2000),
            status varchar(20) NOT NULL DEFAULT 'new',
            company_alias varchar(63),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT pk_demo_requests PRIMARY KEY (id),
            CONSTRAINT ck_demo_requests_status_allowed
                CHECK (status IN ('new', 'contacted', 'onboarded', 'declined'))
        )
    """)
    op.execute("CREATE INDEX ix_demo_requests_created_at ON companies.demo_requests (created_at)")
    op.execute("ALTER TABLE companies.demo_requests ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE companies.demo_requests FORCE ROW LEVEL SECURITY")
    # The public form may only add a brand-new request; reading and changing is for platform admins.
    op.execute("""CREATE POLICY demo_requests_insert ON companies.demo_requests FOR INSERT
                  WITH CHECK (status = 'new' AND company_alias IS NULL)""")
    op.execute("""CREATE POLICY demo_requests_read ON companies.demo_requests FOR SELECT
                  USING (tenancy.is_platform_admin())""")
    op.execute("""CREATE POLICY demo_requests_update ON companies.demo_requests FOR UPDATE
                  USING (tenancy.is_platform_admin()) WITH CHECK (tenancy.is_platform_admin())""")
    op.execute("GRANT SELECT, INSERT, UPDATE ON companies.demo_requests TO core_app")


def downgrade() -> None:
    op.execute("DROP TABLE companies.demo_requests")
    op.execute("DROP FUNCTION tenancy.is_platform_admin()")
