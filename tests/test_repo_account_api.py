"""Repo Account GET routes composed with real temporary SQLite storage."""

import sqlite3
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import UUID

from fastapi.testclient import TestClient

from src.backend.domain.repo_account import RepoAccount
from src.backend.infrastructure.adapters.sqlite.sqlite_adapter import SQLiteAdapter
from src.backend.infrastructure.database.project_db import ProjectDB
from src.backend.infrastructure.database.repo_account_db import RepoAccountDB
from src.backend.services.api.project_api import create_app
from src.backend.services.models.repo_account import RepoAccountCreate
from src.backend.services.project_service import ProjectService
from src.backend.services.repo_account_service import RepoAccountService


class RepoAccountApiTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "accounts #% 雪.sqlite3"
        with closing(SQLiteAdapter(self.path)) as adapter:
            service = RepoAccountService(RepoAccountDB(adapter))
            self.accounts = (
                service.create(RepoAccountCreate(github_id=9007199254740993, login="example-user", account_type="user", label="Personal")),
                service.create(RepoAccountCreate(github_id=2**63 - 1, login="example-org", account_type="organization")),
            )
            self.project = ProjectService(ProjectDB(adapter)).create(repo_account_uid=self.accounts[0].uid, github_repository_id=101, name="Existing", description="Preserved", github_repository="example-user/repo")
        self.client = TestClient(create_app(self.path), base_url="http://127.0.0.1")
        self.addCleanup(self.client.close)

    def test_list_and_get_return_actual_models_with_exact_github_ids(self):
        response = self.client.get("/api/repo-accounts")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [account.model_dump(mode="json") for account in self.accounts])
        self.assertEqual(response.headers["cache-control"], "no-store")
        for account in self.accounts:
            response = self.client.get(f"/api/repo-accounts/{account.uid}")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), account.model_dump(mode="json"))
            self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(self.client.get("/api/projects").json(), [self.project.model_dump(mode="json")])
        self.assertEqual(self.client.get(f"/api/projects/{self.project.uid}").json(), self.project.model_dump(mode="json"))

    def test_missing_and_malformed_uuid(self):
        self.assertEqual(self.client.get(f"/api/repo-accounts/{UUID(int=1)}").status_code, 404)
        self.assertEqual(self.client.get("/api/repo-accounts/broken-uid").status_code, 422)

    def test_initialized_empty_table_is_empty(self):
        with closing(SQLiteAdapter(self.path)) as adapter:
            with adapter.transaction() as connection:
                connection.execute("DELETE FROM projects")
                connection.execute("DELETE FROM repo_accounts")
        response = self.client.get("/api/repo-accounts")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

    def assert_unavailable(self, client):
        for route in ("/api/repo-accounts", f"/api/repo-accounts/{self.accounts[0].uid}"):
            with self.subTest(route=route):
                response = client.get(route)
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json(), {"detail": "Repo Account database is unavailable or invalid."})
                self.assertNotIn(str(self.path), response.text)
                self.assertNotIn("Traceback", response.text)

    def test_missing_file_is_not_created_by_app_construction_or_requests(self):
        path = Path(self.directory.name) / "missing" / "absent.sqlite3"
        app = create_app(path)
        self.assertFalse(path.parent.exists())
        with TestClient(app, base_url="http://127.0.0.1") as client:
            self.assert_unavailable(client)
        self.assertFalse(path.parent.exists())

    def test_invalid_file_is_not_replaced(self):
        self.path.write_bytes(b"not SQLite")
        self.assert_unavailable(self.client)
        self.assertEqual(self.path.read_bytes(), b"not SQLite")

    def test_project_only_database_needs_explicit_provisioning_not_implicit_schema(self):
        with closing(SQLiteAdapter(self.path)) as adapter:
            with adapter.transaction() as connection:
                connection.execute("DELETE FROM projects")
                connection.execute("DROP TABLE repo_accounts")
        before = self.path.read_bytes(), self.path.stat().st_mtime_ns
        self.assert_unavailable(self.client)
        self.assertEqual((self.path.read_bytes(), self.path.stat().st_mtime_ns), before)
        self.assertEqual(self.client.get("/api/projects").json(), [])
        with closing(SQLiteAdapter(self.path)) as adapter:
            RepoAccountDB(adapter)
        self.assertEqual(self.client.get("/api/repo-accounts").json(), [])

    def test_invalid_schema_is_unavailable(self):
        with closing(SQLiteAdapter(self.path)) as adapter:
            with adapter.transaction() as connection:
                connection.execute("DELETE FROM projects")
                connection.execute("DROP TABLE repo_accounts")
                connection.execute("CREATE TABLE repo_accounts (uid TEXT)")
        self.assert_unavailable(self.client)

    def test_invalid_stored_values_are_sanitized(self):
        with closing(SQLiteAdapter(self.path)) as adapter:
            ProjectDB(adapter, initialize_schema=False).delete(self.project.uid)
        for column, values in {"uid": ("broken", b"broken"), "github_id": (0, -1, 1.5, "broken"), "login": ("  ", b"bytes"), "label": (b"bytes",)}.items():
            for value in values:
                with self.subTest(column=column, value=value):
                    with closing(SQLiteAdapter(self.path)) as adapter:
                        with adapter.transaction() as connection:
                            # Column names come only from this test-owned allowlist.
                            connection.execute(f"UPDATE repo_accounts SET {column} = ? WHERE github_id = ?", (value, self.accounts[0].github_id))
                    response = self.client.get("/api/repo-accounts")
                    self.assertEqual(response.status_code, 503)
                    self.assertEqual(response.json(), {"detail": "Repo Account database is unavailable or invalid."})
                    with closing(SQLiteAdapter(self.path)) as adapter:
                        with adapter.transaction() as connection:
                            connection.execute("DELETE FROM repo_accounts")
                        RepoAccountDB(adapter).add(RepoAccount(**self.accounts[0].model_dump()))

    def test_reads_do_not_modify_database_or_create_sidecars(self):
        before = self.path.read_bytes(), self.path.stat().st_mtime_ns
        for _ in range(2):
            self.assertEqual(self.client.get("/api/repo-accounts").status_code, 200)
            self.assertEqual(self.client.get(f"/api/repo-accounts/{self.accounts[0].uid}").status_code, 200)
        self.assertEqual((self.path.read_bytes(), self.path.stat().st_mtime_ns), before)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_wal_reads_see_committed_content_or_fail_without_file_mutation(self):
        for keep_writer in (False, True):
            with self.subTest(active_writer=keep_writer), TemporaryDirectory() as folder:
                path = Path(folder) / "wal.sqlite3"
                with closing(sqlite3.connect(path, autocommit=True)) as writer:
                    writer.execute("PRAGMA journal_mode=WAL")
                    with closing(SQLiteAdapter(path)) as adapter:
                        account = RepoAccountService(RepoAccountDB(adapter)).create(RepoAccountCreate(github_id=123, login="in-wal", account_type="user"))
                    writer.execute("UPDATE repo_accounts SET label = 'Committed WAL label'")
                    account = account.model_copy(update={"label": "Committed WAL label"})
                    if not keep_writer:
                        writer.close()
                    before = {file.name: (file.read_bytes(), file.stat().st_mtime_ns) for file in path.parent.iterdir()}
                    with TestClient(create_app(path), base_url="http://127.0.0.1") as client:
                        response = client.get("/api/repo-accounts")
                        self.assertIn(response.status_code, (200, 503))
                        if response.status_code == 200:
                            self.assertEqual(response.json(), [account.model_dump(mode="json")])
                        else:
                            self.assertEqual(response.json(), {"detail": "Repo Account database is unavailable or invalid."})
                    after = {file.name: (file.read_bytes(), file.stat().st_mtime_ns) for file in path.parent.iterdir()}
                    self.assertEqual(after, before)

    def test_mutation_methods_are_unavailable(self):
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            for route in ("/api/repo-accounts", f"/api/repo-accounts/{self.accounts[0].uid}"):
                with self.subTest(method=method, route=route):
                    self.assertEqual(self.client.request(method, route).status_code, 405)

    def test_concurrent_requests_own_one_connection_on_the_same_worker_thread(self):
        events = []

        class ObservedAdapter(SQLiteAdapter):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                events.append((self, "open", threading.get_ident()))

            @contextmanager
            def transaction(self):
                events.append((self, "query", threading.get_ident()))
                with super().transaction() as connection:
                    yield connection

            def close(self):
                events.append((self, "close", threading.get_ident()))
                super().close()

        with patch("src.backend.services.api.project_api.SQLiteAdapter", ObservedAdapter):
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(lambda _: self.client.get("/api/repo-accounts"), range(8)))
        self.assertTrue(all(result.status_code == 200 for result in results))
        self.assertEqual(len({event[0] for event in events}), 8)
        for adapter in {event[0] for event in events}:
            history = [event for event in events if event[0] is adapter]
            self.assertEqual([event[1] for event in history], ["open", "query", "close"])
            self.assertEqual(len({event[2] for event in history}), 1)


if __name__ == "__main__":
    unittest.main()
