"""Runs the core API's migrations as the core_owner account.

The record of applied migrations lives in its own schema (core_migrations), apart from the module schemas.
"""

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, text

import app.modules.companies.models  # noqa: F401  (registers the module's tables)
import app.modules.partners.models  # noqa: F401
import app.modules.purchasing.models  # noqa: F401
import app.modules.sales.models  # noqa: F401
import app.modules.payables.models  # noqa: F401
import app.modules.disputes.models  # noqa: F401
import app.modules.collections.models  # noqa: F401
import app.modules.catalogue.models  # noqa: F401
import app.modules.partner_api.models  # noqa: F401
from app.shared.models import Base

VERSION_SCHEMA = "core_migrations"
MODULE_SCHEMAS = {"companies", "partners", "purchasing", "sales", "payables", "disputes", "collections", "catalogue", "partner_api"}  # add each new module's schema here

if context.config.config_file_name:
    fileConfig(context.config.config_file_name)  # logging settings from alembic.ini


def include_name(name, type_, parent_names) -> bool:
    """Compare only the module schemas, never public or the migration record."""
    if type_ == "schema":
        return name in MODULE_SCHEMAS
    return True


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
            target_metadata=Base.metadata,  # the models: used by "alembic check" and autogenerate
            include_schemas=True,
            include_name=include_name,
            version_table_schema=VERSION_SCHEMA,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    raise SystemExit("Offline (SQL script) mode is not used in this project.")
run_migrations()
