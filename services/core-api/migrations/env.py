"""Runs the core API's migrations as the core_owner account.

The record of applied migrations lives in its own schema (core_migrations), apart from the module schemas.
"""

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, text

VERSION_SCHEMA = "core_migrations"

if context.config.config_file_name:
    fileConfig(context.config.config_file_name)  # logging settings from alembic.ini


def run_migrations() -> None:
    url = os.environ.get("CORE_API_MIGRATION_DATABASE_URL")
    if not url:
        raise SystemExit("Set CORE_API_MIGRATION_DATABASE_URL (core_owner account) to run migrations.")

    engine = create_engine(url)
    with engine.connect() as connection:
        connection.execute(text(f"CREATE SCHEMA IF NOT EXISTS {VERSION_SCHEMA}"))
        connection.commit()

        context.configure(
            connection=connection,
            target_metadata=None,  # set to the modules' table metadata once models exist
            version_table_schema=VERSION_SCHEMA,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    raise SystemExit("Offline (SQL script) mode is not used in this project.")
run_migrations()
