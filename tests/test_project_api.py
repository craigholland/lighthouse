"""Read-only API integration against real, test-owned SQLite files."""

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

from src.backend.infrastructure.adapters.sqlite.sqlite_adapter import SQLiteAdapter
from src.backend.infrastructure.database.project_db import ProjectDB
from src.backend.services.api.project_api import create_app
from src.backend.services.project_service import ProjectService
from tests.project_fixtures import ACCOUNT_ID, provision_owner


class ProjectApiTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "projects #% 雪.sqlite3"
        with closing(SQLiteAdapter(self.path)) as adapter:
            provision_owner(adapter)
            service = ProjectService(ProjectDB(adapter))
            self.project = service.create(repo_account_uid=ACCOUNT_ID, github_repository_id=9007199254740993, name="Lighthouse", description="Persistent description", github_repository="owner/repo")
        self.client = TestClient(create_app(self.path), base_url="http://127.0.0.1")
        self.addCleanup(self.client.close)

    def test_list_existing_projects_returns_existing_models(self):
        response = self.client.get("/api/projects")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [self.project.model_dump(mode="json")])
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_get_by_uuid_returns_persisted_attributes(self):
        response = self.client.get(f"/api/projects/{self.project.uid}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), self.project.model_dump(mode="json"))

    def test_additive_association_fields_preserve_exact_numeric_identity(self):
        response = self.client.get(f"/api/projects/{self.project.uid}")
        self.assertEqual(response.json()["repo_account_uid"], str(ACCOUNT_ID))
        self.assertEqual(response.json()["github_repository_id"], "9007199254740993")
        self.assertIn('"github_repository_id":"9007199254740993"', response.text)

    def test_not_null_project_uuid_is_enforced_by_sqlite(self):
        with closing(SQLiteAdapter(self.path)) as adapter:
            with self.assertRaises(sqlite3.IntegrityError):
                with adapter.transaction() as connection:
                    connection.execute("UPDATE projects SET uid = NULL")
        self.assertEqual(self.client.get(f"/api/projects/{self.project.uid}").status_code, 200)

    def test_missing_project_is_404(self):
        response = self.client.get(f"/api/projects/{UUID(int=1)}")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json(), {"detail": "Project not found."})

    def test_malformed_uuid_is_a_validation_error(self):
        self.assertEqual(self.client.get("/api/projects/not-a-uuid").status_code, 422)

    def test_empty_initialized_database_is_an_empty_list(self):
        with closing(SQLiteAdapter(self.path)) as adapter:
            ProjectDB(adapter).delete(self.project.uid)
        response = self.client.get("/api/projects")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

    def assert_database_error(self, client):
        for route in ("/api/projects", f"/api/projects/{self.project.uid}"):
            with self.subTest(route=route):
                response = client.get(route)
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json(), {"detail": "Project database is unavailable or invalid."})
                self.assertNotIn(str(self.path), response.text)
                self.assertNotIn("Traceback", response.text)

    def test_missing_database_does_not_get_created(self):
        path = Path(self.directory.name) / "missing" / "no-database.sqlite3"
        with TestClient(create_app(path), base_url="http://127.0.0.1") as client:
            self.assert_database_error(client)
        self.assertFalse(path.exists())
        self.assertFalse(path.parent.exists())

    def test_invalid_database_is_not_reported_as_empty_or_replaced(self):
        self.path.write_bytes(b"not a SQLite database")
        self.assert_database_error(self.client)
        self.assertEqual(self.path.read_bytes(), b"not a SQLite database")

    def test_uninitialized_database_does_not_get_a_schema(self):
        path = Path(self.directory.name) / "empty.sqlite3"
        with closing(sqlite3.connect(path)):
            pass
        with TestClient(create_app(path), base_url="http://127.0.0.1") as client:
            self.assert_database_error(client)
        with closing(sqlite3.connect(path)) as connection:
            self.assertEqual(connection.execute("SELECT name FROM sqlite_master").fetchall(), [])

    def test_invalid_stored_uuid_is_a_sanitized_database_error(self):
        with closing(SQLiteAdapter(self.path)) as adapter:
            with adapter.transaction() as connection:
                connection.execute("UPDATE projects SET uid = ?", ("broken-uid",))
        response = self.client.get("/api/projects")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("broken-uid", response.text)

    def test_non_text_stored_uuid_types_are_sanitized_database_errors(self):
        for value in (b"not-a-uuid", 42, 1.5):
            with self.subTest(value=value):
                with closing(SQLiteAdapter(self.path)) as adapter:
                    repository = ProjectDB(adapter)
                    with adapter.transaction() as connection:
                        connection.execute("UPDATE projects SET uid = ?", (value,))
                    with self.assertRaises(sqlite3.DataError):
                        repository.list()
                response = self.client.get("/api/projects")
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json(), {"detail": "Project database is unavailable or invalid."})

    def assert_non_modifying_wal_reads(self, path, project):
        # The fixture's writer stays idle while comparing every database file,
        # including WAL/SHM. A read must see committed WAL content or fail
        # honestly; an immutable main-file-only fallback is not acceptable.
        before = {file.name: (file.read_bytes(), file.stat().st_mtime_ns) for file in path.parent.iterdir()}
        with TestClient(create_app(path), base_url="http://127.0.0.1") as client:
            response = client.get("/api/projects")
            self.assertIn(response.status_code, (200, 503))
            if response.status_code == 200:
                self.assertEqual(response.json(), [project.model_dump(mode="json")])
            else:
                self.assertEqual(response.json(), {"detail": "Project database is unavailable or invalid."})
        after = {file.name: (file.read_bytes(), file.stat().st_mtime_ns) for file in path.parent.iterdir()}
        self.assertEqual(after, before)

    def test_checkpointed_wal_is_read_without_sidecars_or_rejected_without_creating_them(self):
        path = Path(self.directory.name) / "closed-wal.sqlite3"
        with closing(sqlite3.connect(path, autocommit=True)) as writer:
            self.assertEqual(writer.execute("PRAGMA journal_mode=WAL").fetchone(), ("wal",))
            with closing(SQLiteAdapter(path)) as adapter:
                provision_owner(adapter)
                project = ProjectService(ProjectDB(adapter)).create(
                    repo_account_uid=ACCOUNT_ID, github_repository_id=101,
                    name="WAL project", description="", github_repository="owner/repo"
                )
        self.assertFalse(Path(str(path) + "-wal").exists())
        self.assertFalse(Path(str(path) + "-shm").exists())
        self.assert_non_modifying_wal_reads(path, project)

    def test_active_wal_is_not_modified_or_silently_ignored(self):
        path = Path(self.directory.name) / "active-wal.sqlite3"
        with closing(sqlite3.connect(path, autocommit=True)) as writer:
            self.assertEqual(writer.execute("PRAGMA journal_mode=WAL").fetchone(), ("wal",))
            with closing(SQLiteAdapter(path)) as adapter:
                provision_owner(adapter)
                project = ProjectService(ProjectDB(adapter)).create(
                    repo_account_uid=ACCOUNT_ID, github_repository_id=101,
                    name="Committed in WAL", description="Before WAL commit", github_repository="owner/repo"
                )
            writer.execute("UPDATE projects SET description = ? WHERE uid = ?", ("Uncheckpointed content", str(project.uid)))
            project = project.model_copy(update={"description": "Uncheckpointed content"})
            self.assertGreater(Path(str(path) + "-wal").stat().st_size, 0)
            self.assert_non_modifying_wal_reads(path, project)

    def test_invalid_stored_model_is_a_sanitized_database_error(self):
        with closing(SQLiteAdapter(self.path)) as adapter:
            with adapter.transaction() as connection:
                connection.execute("UPDATE projects SET github_repository = ?", ("malformed",))
        self.assert_database_error(self.client)

    def test_reads_leave_database_bytes_and_modification_time_unchanged(self):
        before = self.path.read_bytes(), self.path.stat().st_mtime_ns
        for _ in range(3):
            self.assertEqual(self.client.get("/api/projects").status_code, 200)
            self.assertEqual(self.client.get(f"/api/projects/{self.project.uid}").status_code, 200)
        self.assertEqual((self.path.read_bytes(), self.path.stat().st_mtime_ns), before)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_read_only_connection_rejects_actual_writes(self):
        with closing(SQLiteAdapter(self.path, read_only=True)) as adapter:
            repository = ProjectDB(adapter, initialize_schema=False)
            self.assertEqual(repository.get(self.project.uid).uid, self.project.uid)
            with self.assertRaises(sqlite3.OperationalError):
                repository.delete(self.project.uid)
        self.assertEqual(self.client.get(f"/api/projects/{self.project.uid}").status_code, 200)

    def test_read_only_memory_selection_is_rejected(self):
        with self.assertRaises(ValueError):
            SQLiteAdapter(":memory:", read_only=True)

    def test_general_project_writes_remain_absent_and_registration_requires_protection(self):
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            for path in ("/api/projects", f"/api/projects/{self.project.uid}"):
                with self.subTest(method=method, path=path):
                    expected = 403 if method == "POST" and path == "/api/projects" else 405
                    self.assertEqual(self.client.request(method, path).status_code, expected)
        self.assertEqual(self.client.get("/docs").status_code, 404)

    def test_local_cors_allowlist_and_host_validation(self):
        response = self.client.options("/api/projects", headers={"Origin": "http://tauri.localhost", "Access-Control-Request-Method": "GET"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["access-control-allow-origin"], "http://tauri.localhost")
        response = self.client.options("/api/projects", headers={"Origin": "https://untrusted.example", "Access-Control-Request-Method": "GET"})
        self.assertEqual(response.status_code, 400)
        self.assertNotIn("access-control-allow-origin", response.headers)
        self.assertEqual(self.client.get("/api/projects", headers={"Host": "untrusted.example"}).status_code, 400)

    def test_request_connections_are_created_used_and_closed_on_one_worker_thread(self):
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
                responses = list(pool.map(lambda _: self.client.get("/api/projects"), range(12)))
        self.assertTrue(all(response.status_code == 200 for response in responses))
        connections = {event[0] for event in events}
        self.assertEqual(len(connections), 12)
        for connection in connections:
            history = [event for event in events if event[0] is connection]
            self.assertEqual([event[1] for event in history], ["open", "query", "close"])
            self.assertEqual(len({event[2] for event in history}), 1)
