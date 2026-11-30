"""Actual Repo Account persistence through the shared SQLiteAdapter."""

from tests.transaction_fakes import NoopTransactions

import sqlite3
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from src.backend.domain.repo_account import RepoAccount
from src.backend.infrastructure.adapters.sqlite.sqlite_adapter import SQLiteAdapter
from src.backend.infrastructure.database.project_db import ProjectDB
from src.backend.infrastructure.database.repo_account_db import RepoAccountDB
from src.backend.services.models.repo_account import RepoAccountCreate
from src.backend.services.project_service import ProjectService
from src.backend.services.repo_account_service import RepoAccountService


class SQLiteRepoAccountTests(unittest.TestCase):
    def setUp(self):
        self.adapter = SQLiteAdapter(":memory:")
        self.addCleanup(self.adapter.close)
        self.repository = RepoAccountDB(self.adapter)
        self.account = RepoAccount(uuid4(), 9007199254740993, "owner", "user", "Personal")

    def test_insert_get_list_both_types_and_exact_numeric_uuid_roundtrip(self):
        organization = RepoAccount(uuid4(), 2**63 - 1, "example-org", "organization")
        self.repository.add(self.account)
        self.repository.add(organization)
        self.assertEqual(self.repository.get(self.account.uid), self.account)
        self.assertEqual(self.repository.get(organization.uid), organization)
        self.assertEqual(self.repository.list(), (self.account, organization))
        with self.adapter.transaction() as connection:
            rows = connection.execute("SELECT uid, github_id, typeof(github_id) FROM repo_accounts").fetchall()
        self.assertEqual(rows, [(str(self.account.uid), self.account.github_id, "integer"), (str(organization.uid), organization.github_id, "integer")])

    def test_empty_and_missing(self):
        self.assertEqual(self.repository.list(), ())
        self.assertIsNone(self.repository.get(uuid4()))

    def test_duplicate_github_identity_and_uuid_fail_without_replacement(self):
        self.repository.add(self.account)
        for duplicate in (replace(self.account, uid=uuid4(), login="renamed"), replace(self.account, github_id=456)):
            with self.subTest(account=duplicate), self.assertRaises(sqlite3.IntegrityError):
                self.repository.add(duplicate)
        self.assertEqual(self.repository.list(), (self.account,))

    def test_schema_enforces_account_types_and_default_label(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.repository.add(replace(self.account, account_type="team"))
        with self.adapter.transaction() as connection:
            connection.execute("INSERT INTO repo_accounts (uid, github_id, login, account_type) VALUES (?, ?, ?, ?)", (str(self.account.uid), 123, "org", "organization"))
        self.assertEqual(self.repository.get(self.account.uid).label, "")

    def test_parameterized_text_is_data_not_sql(self):
        account = replace(self.account, login="owner'; DROP TABLE projects;--", label="quoted ' label")
        self.repository.add(account)
        self.assertEqual(self.repository.get(account.uid), account)

    def test_explicit_initialization_is_repeatable_and_preserves_existing_projects(self):
        with closing(SQLiteAdapter(":memory:")) as adapter:
            accounts = RepoAccountDB(adapter)
            accounts.add(self.account)
            project_db = ProjectDB(adapter)
            project = ProjectService(project_db, transactions=NoopTransactions()).create(repo_account_uid=self.account.uid, github_repository_id=101, name="Existing", description="Kept", github_repository="owner/repo")
            with adapter.transaction() as connection:
                before = connection.execute("SELECT sql FROM sqlite_master WHERE name = 'projects'").fetchone()
            RepoAccountDB(adapter)
            self.assertEqual(accounts.list(), (self.account,))
            self.assertEqual(ProjectService(project_db, transactions=NoopTransactions()).get(project.uid), project)
            with adapter.transaction() as connection:
                self.assertEqual(connection.execute("SELECT sql FROM sqlite_master WHERE name = 'projects'").fetchone(), before)

    def test_file_persistence_across_close_reopen_and_protocol_interchangeability(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "accounts.sqlite3"
            with closing(SQLiteAdapter(path)) as adapter:
                service = RepoAccountService(RepoAccountDB(adapter), transactions=NoopTransactions())
                created = service.create(RepoAccountCreate(github_id=123, login="owner", account_type="user"))
            with closing(SQLiteAdapter(path)) as adapter:
                service = RepoAccountService(RepoAccountDB(adapter, initialize_schema=False), transactions=NoopTransactions())
                self.assertEqual(service.get(created.uid), created)
                self.assertEqual(service.list(), (created,))

    def test_no_initialization_skips_schema_and_missing_schema_failure_propagates(self):
        with closing(SQLiteAdapter(":memory:")) as adapter:
            repository = RepoAccountDB(adapter, initialize_schema=False)
            with adapter.transaction() as connection:
                self.assertEqual(connection.execute("SELECT name FROM sqlite_master").fetchall(), [])
            for action in (lambda: repository.add(self.account), repository.list, lambda: repository.get(self.account.uid)):
                with self.assertRaises(sqlite3.OperationalError):
                    action()

    def test_closed_connection_failure_propagates(self):
        with closing(SQLiteAdapter(":memory:")) as adapter:
            repository = RepoAccountDB(adapter)
        for action in (lambda: repository.add(self.account), repository.list, lambda: repository.get(self.account.uid)):
            with self.assertRaises(sqlite3.ProgrammingError):
                action()

    def test_read_only_access_rejects_insert_update_delete_and_schema_initialization(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "accounts.sqlite3"
            with closing(SQLiteAdapter(path)) as adapter:
                RepoAccountDB(adapter).add(self.account)
            before = path.read_bytes(), path.stat().st_mtime_ns
            with closing(SQLiteAdapter(path, read_only=True)) as adapter:
                repository = RepoAccountDB(adapter, initialize_schema=False)
                self.assertEqual(repository.list(), (self.account,))
                with self.assertRaises(sqlite3.OperationalError):
                    repository.add(replace(self.account, uid=uuid4(), github_id=456))
                for sql in ("UPDATE repo_accounts SET login = 'changed'", "DELETE FROM repo_accounts", "CREATE TABLE unrelated (uid TEXT)"):
                    with self.subTest(sql=sql), self.assertRaises(sqlite3.OperationalError):
                        with adapter.transaction() as connection:
                            connection.execute(sql)
            self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), before)
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_malformed_stored_uuid_types_raise_database_error(self):
        self.repository.add(self.account)
        for value in (b"broken", "broken", 42, 1.5):
            with self.subTest(value=value):
                with self.adapter.transaction() as connection:
                    connection.execute("UPDATE repo_accounts SET uid = ?", (value,))
                with self.assertRaises(sqlite3.DataError):
                    self.repository.list()

    def test_uid_is_explicitly_non_null_and_not_an_external_identity_alias(self):
        self.repository.add(self.account)
        with self.assertRaises(sqlite3.IntegrityError):
            with self.adapter.transaction() as connection:
                connection.execute("UPDATE repo_accounts SET uid = NULL")
        self.assertEqual(self.repository.get(self.account.uid), self.account)
        self.assertFalse(hasattr(self.account, "id"))


if __name__ == "__main__":
    unittest.main()
