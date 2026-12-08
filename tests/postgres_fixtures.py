"""Create isolated PostgreSQL databases through Alembic on the actual runtime engine."""

from contextlib import contextmanager
import os
from pathlib import Path
import unittest
from uuid import UUID, uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from src.backend.domain.repo_account import RepoAccount
from src.backend.infrastructure.database.sqlalchemy.session import Database
from src.backend.services.api.project_api import create_app
from src.backend.services.project_service import ProjectService
from src.backend.services.repo_account_service import RepoAccountService

ROOT = Path(__file__).resolve().parents[1]


class PostgresTestCase(unittest.TestCase):
    """Own a fresh generated database per test; credentials come only from test config."""

    def setUp(self):
        configured = os.getenv("LIGHTHOUSE_TEST_DATABASE_URL")
        if not configured:
            self.skipTest("Set LIGHTHOUSE_TEST_DATABASE_URL to a disposable PostgreSQL 17 cluster")
        self._admin_url = make_url(configured)
        if self._admin_url.drivername != "postgresql+psycopg":
            raise ValueError("PostgreSQL tests require Psycopg 3")
        self.database_name = "lighthouse_test_" + uuid4().hex
        self.url = self._admin_url.set(database=self.database_name).render_as_string(hide_password=False)
        self.database = None
        self._scope = None
        self._admin = create_engine(self._admin_url, isolation_level="AUTOCOMMIT", hide_parameters=True,
                                    connect_args={"connect_timeout": 5})
        with self._admin.connect() as connection:
            connection.exec_driver_sql(f'CREATE DATABASE "{self.database_name}"')
        self.addCleanup(self._destroy)
        self.migrate()
        self.database = Database(self.url)
        self._scope = self.database.open()
        self.resources = self._scope.__enter__()
        self.accounts = RepoAccountService(self.resources.accounts, self.resources.transactions)
        self.projects = ProjectService(self.resources.projects, self.resources.transactions, self.resources.audit)

    def migrate(self, revision="head"):
        engine = create_engine(self.url, hide_parameters=True)
        try:
            with engine.begin() as connection:
                configuration = Config(str(ROOT / "alembic.ini"))
                configuration.attributes["connection"] = connection
                command.upgrade(configuration, revision)
        finally:
            engine.dispose()

    def owner(self, *, uid=UUID(int=2), github_id=10, login="owner", account_type="user", label=""):
        account = RepoAccount(uid, github_id, login, account_type, label)
        with self.resources.transactions.transaction():
            self.resources.accounts.add(account)
        return account

    def app(self, **graph):
        application = create_app(self.url, **graph)
        self.addCleanup(application.state.database.dispose)
        return application

    @contextmanager
    def connection(self):
        with self.database.engine.begin() as connection:
            yield connection

    def _destroy(self):
        if self._scope is not None:
            self._scope.__exit__(None, None, None)
        if self.database is not None:
            self.database.dispose()
        assert self.database_name.startswith("lighthouse_test_") and len(self.database_name) == 48
        try:
            with self._admin.connect() as connection:
                connection.exec_driver_sql(f'DROP DATABASE IF EXISTS "{self.database_name}" WITH (FORCE)')
        finally:
            self._admin.dispose()
