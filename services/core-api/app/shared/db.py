"""Database connection for the running API (restricted core_app account)."""

from functools import lru_cache

from sqlalchemy import Engine, create_engine, text

from app.config import settings


@lru_cache
def get_engine() -> Engine:
    """Create the connection pool once, on first use."""
    if not settings.database_url:
        raise RuntimeError("CORE_API_DATABASE_URL is not set")
    return create_engine(
        settings.database_url,
        pool_size=5,
        max_overflow=5,
        pool_pre_ping=True,  # replace connections the database has closed
        connect_args={"connect_timeout": 3},
    )


def database_is_reachable() -> bool:
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
