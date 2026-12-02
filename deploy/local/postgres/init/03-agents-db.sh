#!/bin/bash
# Runs once, the first time the PostgreSQL volume is created.
# Creates a separate database and user for the AI agents service (ADR 0005): conversations and actions waiting for
# approval. It has no access to the business data, which it only reaches through the core API.
# For an existing volume, run the same two statements once by hand (see deploy/local/README.md).
set -e

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    CREATE USER agents WITH PASSWORD '${AGENTS_DB_PASSWORD}';
    CREATE DATABASE agents OWNER agents;
EOSQL
