#!/bin/bash
# Runs once, the first time the PostgreSQL volume is created.
# Creates the two database accounts of the core API (ADR 0003, ADR 0004):
# - core_owner: owns the core API's schemas and tables; used only to run migrations (Alembic)
# - core_app:   used by the running API; can read and write rows, cannot create or change tables,
#               and cannot bypass row-level security
set -e

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    CREATE ROLE core_owner LOGIN PASSWORD '${CORE_DB_OWNER_PASSWORD}' NOSUPERUSER NOCREATEDB NOCREATEROLE;
    CREATE ROLE core_app LOGIN PASSWORD '${CORE_DB_APP_PASSWORD}' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;

    -- Only named accounts may connect to the SupplySense database.
    REVOKE ALL ON DATABASE ${POSTGRES_DB} FROM PUBLIC;
    GRANT CONNECT ON DATABASE ${POSTGRES_DB} TO core_owner, core_app;

    -- Only the owner account may create schemas (one per module, created by migrations).
    GRANT CREATE ON DATABASE ${POSTGRES_DB} TO core_owner;
EOSQL
