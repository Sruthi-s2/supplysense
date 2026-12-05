"""Partner API keys, and where every sales order and supplier invoice came from (its channel).

    partner_api.api_keys      one active key per partner (company, partner); only a SHA-256 hash is kept
    partner_api.idempotency   the answer to each Idempotency-Key, so a retried call never creates twice
    partner_api.api_calls     audit log: every call made with a key
    sales.sales_orders.channel         supplysense | api | email | manual
    payables.supplier_invoices.channel supplysense | api | email | manual

A partner's system has no company in its URL: the key says which company it belongs to. Before the company is
known, row-level security would hide every key, so the key is found by its public prefix through one function,
partner_api.find_key(), that runs as the owner of the table. For that reason api_keys has row-level security
ENABLED but not FORCED (the owner, and only that function, sees every key); core_app sees only its company's keys.

Revision ID: 0018
Revises: 0017
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None

SCHEMA = "partner_api"
CHANNELS = "('supplysense', 'api', 'email', 'manual')"


def uuid_col(name: str, **kwargs) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), nullable=kwargs.pop("nullable", False), **kwargs)


def _add_channel(table: str, source_column: str, schema: str) -> None:
    op.execute(f"ALTER TABLE {schema}.{table} ADD COLUMN channel varchar(20) NOT NULL DEFAULT 'manual'")
    # Existing rows: the migration runs as the owner, so lift FORCE for the backfill only.
    op.execute(f"ALTER TABLE {schema}.{table} NO FORCE ROW LEVEL SECURITY")
    op.execute(f"UPDATE {schema}.{table} SET channel = 'supplysense' WHERE {source_column} IS NOT NULL")
    op.execute(f"ALTER TABLE {schema}.{table} FORCE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {schema}.{table} ADD CONSTRAINT ck_{table}_channel_allowed CHECK (channel IN {CHANNELS})")
    # A document from a partner's system has no person who typed it in.
    op.execute(f"ALTER TABLE {schema}.{table} DROP CONSTRAINT ck_{table}_has_origin")
    op.execute(f"""ALTER TABLE {schema}.{table} ADD CONSTRAINT ck_{table}_has_origin
                   CHECK (created_by IS NOT NULL OR {source_column} IS NOT NULL OR channel = 'api')""")


def _drop_channel(table: str, source_column: str, schema: str) -> None:
    op.execute(f"ALTER TABLE {schema}.{table} DROP CONSTRAINT ck_{table}_has_origin")
    op.execute(f"""ALTER TABLE {schema}.{table} ADD CONSTRAINT ck_{table}_has_origin
                   CHECK (created_by IS NOT NULL OR {source_column} IS NOT NULL)""")
    op.execute(f"ALTER TABLE {schema}.{table} DROP COLUMN channel")


def upgrade() -> None:
    _add_channel("sales_orders", "source_purchase_order_id", "sales")
    _add_channel("supplier_invoices", "source_invoice_id", "payables")

    op.execute(f"CREATE SCHEMA {SCHEMA}")
    op.execute(f"GRANT USAGE ON SCHEMA {SCHEMA} TO core_app")
    op.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA {SCHEMA} GRANT SELECT, INSERT, UPDATE ON TABLES TO core_app")
    op.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA {SCHEMA} GRANT EXECUTE ON FUNCTIONS TO core_app")

    op.create_table(
        "api_keys",
        uuid_col("id", server_default=sa.text("gen_random_uuid()")),
        uuid_col("company_id"),
        uuid_col("partner_id"),
        sa.Column("prefix", sa.String(16), nullable=False),
        sa.Column("key_hash", sa.String(64), nullable=False),
        sa.Column("scopes", postgresql.ARRAY(sa.String(30)), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        uuid_col("created_by"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_api_keys"),
        sa.UniqueConstraint("prefix", name="uq_api_keys_prefix"),
        schema=SCHEMA,
    )
    op.create_index("ix_api_keys_company_id_partner_id", "api_keys", ["company_id", "partner_id"], schema=SCHEMA)
    op.create_index("uq_api_keys_one_active_per_partner", "api_keys", ["company_id", "partner_id"], unique=True,
                    schema=SCHEMA, postgresql_where=sa.text("revoked_at IS NULL"))

    op.create_table(
        "idempotency",
        uuid_col("api_key_id"),
        sa.Column("idempotency_key", sa.String(100), nullable=False),
        uuid_col("company_id"),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("response", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("api_key_id", "idempotency_key", name="pk_idempotency"),
        sa.ForeignKeyConstraint(["api_key_id"], [f"{SCHEMA}.api_keys.id"], name="fk_idempotency_api_key_id_api_keys"),
        schema=SCHEMA,
    )

    op.create_table(
        "api_calls",
        uuid_col("id", server_default=sa.text("gen_random_uuid()")),
        uuid_col("company_id"),
        uuid_col("api_key_id"),
        uuid_col("partner_id"),
        sa.Column("method", sa.String(10), nullable=False),
        sa.Column("path", sa.String(300), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.String(100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_api_calls"),
        sa.ForeignKeyConstraint(["api_key_id"], [f"{SCHEMA}.api_keys.id"], name="fk_api_calls_api_key_id_api_keys"),
        schema=SCHEMA,
    )
    op.create_index("ix_api_calls_company_id_created_at", "api_calls", ["company_id", "created_at"], schema=SCHEMA)

    for table in ("api_keys", "idempotency", "api_calls"):
        op.execute(f"ALTER TABLE {SCHEMA}.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY {table}_all ON {SCHEMA}.{table} FOR ALL
                       USING (company_id = tenancy.current_company_id())
                       WITH CHECK (company_id = tenancy.current_company_id())""")
    # Forced on the tables nobody needs to read across companies; api_keys stays unforced (see above).
    op.execute(f"ALTER TABLE {SCHEMA}.idempotency FORCE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {SCHEMA}.api_calls FORCE ROW LEVEL SECURITY")

    op.execute(f"""
        CREATE FUNCTION {SCHEMA}.find_key(key_prefix text)
        RETURNS TABLE (id uuid, company_id uuid, partner_id uuid, key_hash varchar, scopes varchar[],
                       expires_at timestamptz, revoked_at timestamptz)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
            SELECT k.id, k.company_id, k.partner_id, k.key_hash, k.scopes, k.expires_at, k.revoked_at
            FROM {SCHEMA}.api_keys k WHERE k.prefix = key_prefix
        $$
    """)
    op.execute(f"REVOKE ALL ON FUNCTION {SCHEMA}.find_key(text) FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {SCHEMA}.find_key(text) TO core_app")


def downgrade() -> None:
    op.execute(f"DROP SCHEMA {SCHEMA} CASCADE")
    _drop_channel("supplier_invoices", "source_invoice_id", "payables")
    _drop_channel("sales_orders", "source_purchase_order_id", "sales")
