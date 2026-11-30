"""Run explicitly invoked Alembic operations using non-logged external configuration."""

import os

from alembic import context

from src.backend.infrastructure.database import models
from src.backend.infrastructure.database.sqlalchemy.base import Base
from src.backend.infrastructure.database.sqlalchemy.engine import build_engine


def run() -> None:
    """Own migration connection/transaction lifetime; ordinary application never calls this.

    Configuration comes from LIGHTHOUSE_DATABASE_URL or an explicitly supplied
    connection in Alembic's programmatic Config. No schema creation occurs on import
    of backend modules. Connection URLs and parameters are never logged here.
    """
    config = context.config
    connection = config.attributes.get("connection")
    if connection is not None:
        _migrate(connection)
        return
    url = os.environ.get("LIGHTHOUSE_DATABASE_URL", "")
    if not url:
        raise ValueError("Set LIGHTHOUSE_DATABASE_URL for the explicit Alembic operation")
    if context.is_offline_mode():
        context.configure(url=url, target_metadata=Base.metadata, literal_binds=True, version_table_schema="public")
        with context.begin_transaction():
            context.run_migrations()
        return
    engine = build_engine(url)
    try:
        with engine.connect() as connection:
            _migrate(connection)
    finally:
        engine.dispose()


def _migrate(connection) -> None:
    """Apply reviewed revisions inside Alembic's PostgreSQL DDL transaction."""
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True,
                      version_table_schema="public")
    with context.begin_transaction():
        context.run_migrations()


run()
