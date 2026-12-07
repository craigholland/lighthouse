"""Construct PostgreSQL/Psycopg engines explicitly without connecting on import."""

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine, URL, make_url

from src.backend.domain.errors import messages as error_messages


def build_engine(database_url: str | URL, *, pool_size: int = 5, max_overflow: int = 5) -> Engine:
    """Configure the sole runtime database with bounded connection acquisition.

    Args:
        database_url: Explicit PostgreSQL/Psycopg URL; never logged or persisted here.
        pool_size: Retained connections per process.
        max_overflow: Temporary additional connections under concurrent requests.

    Returns:
        Lazy engine owned/disposed by the composing application.

    Raises:
        ValueError: Configuration selects an unsupported driver or lacks a database.

    No fallback, filesystem database, schema provisioning or connection is created.
    PostgreSQL version and Alembic readiness are checked in explicit request scopes.
    """
    try:
        url = make_url(database_url)
        if url.drivername != "postgresql+psycopg" or not url.database:
            raise ValueError
    except Exception:
        raise ValueError(error_messages.CONFIGURE_A_POSTGRESQL_URL_USING_THE_PSYCOPG_3_DRIVER) from None
    return create_engine(url, pool_pre_ping=True, pool_size=pool_size, max_overflow=max_overflow,
                         pool_timeout=10, hide_parameters=True, echo=False,
                         connect_args={"connect_timeout": 5, "application_name": "Lighthouse",
                                       "options": "-csearch_path=public -cstatement_timeout=15000 -clock_timeout=5000"})
