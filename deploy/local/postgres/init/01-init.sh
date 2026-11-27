#!/bin/bash
# Runs once, the first time the PostgreSQL volume is created.
# - enables pgvector in the main SupplySense database
# - creates a separate database and user for Keycloak (ADR 0002)
set -e

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    CREATE EXTENSION IF NOT EXISTS vector;
    CREATE USER keycloak WITH PASSWORD '${KEYCLOAK_DB_PASSWORD}';
    CREATE DATABASE keycloak OWNER keycloak;
EOSQL
