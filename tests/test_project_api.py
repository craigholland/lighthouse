"""Preserve Project HTTP behavior through real PostgreSQL and explicit read scopes."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import threading
from unittest.mock import patch
from uuid import UUID

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DataError, IntegrityError

from src.backend.infrastructure.database.repositories._operations import operation
from src.backend.infrastructure.database.repositories.project_repository import ProjectRepository
from src.backend.infrastructure.database.sqlalchemy.session import Database
from src.backend.services.api.project_api import create_app
from tests.postgres_fixtures import PostgresTestCase, ROOT


class ProjectApiTests(PostgresTestCase):
    def setUp(self):
        super().setUp()
        self.owner()
        self.project = self.projects.create(repo_account_uid=UUID(int=2), github_repository_id=9007199254740993,
            name="Lighthouse", description="Persistent description", github_repository="owner/repo")
        self.application = self.app()
        self.client = TestClient(self.application, base_url="http://127.0.0.1")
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
        self.assertEqual(response.json()["repo_account_uid"], str(UUID(int=2)))
        self.assertEqual(response.json()["github_repository_id"], "9007199254740993")
        self.assertIn('"github_repository_id":"9007199254740993"', response.text)

    def test_native_uuid_and_not_null_are_enforced_by_postgresql(self):
        for statement in ("UPDATE projects SET uid = NULL", "UPDATE projects SET uid = 'not-a-uuid'"):
            with self.assertRaises((DataError, IntegrityError)):
                with self.connection() as connection: connection.exec_driver_sql(statement)
        self.assertEqual(self.client.get(f"/api/projects/{self.project.uid}").status_code, 200)

    def test_missing_project_is_404(self):
        response = self.client.get(f"/api/projects/{UUID(int=1)}")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json(), {"detail":"Project not found."})

    def test_malformed_uuid_is_a_validation_error(self):
        self.assertEqual(self.client.get("/api/projects/not-a-uuid").status_code, 422)

    def test_empty_migrated_database_is_an_empty_list(self):
        # Remove fixture data directly; application deletion now retains Projects.
        with self.connection() as connection:
            connection.execute(text("DELETE FROM projects WHERE uid=:uid"), {"uid": self.project.uid})
        response = self.client.get("/api/projects")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

    def assert_database_error(self, client):
        for route in ("/api/projects", f"/api/projects/{self.project.uid}"):
            response = client.get(route)
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json(), {"detail":"Project database is unavailable or invalid."})
            self.assertNotIn("Traceback", response.text)
            self.assertFalse(make_url(self.url).password in response.text, "Connection secret disclosed")

    def test_missing_database_is_not_created(self):
        missing = "lighthouse_missing_" + self.database_name.removeprefix("lighthouse_test_")
        application = create_app(make_url(self.url).set(database=missing).render_as_string(hide_password=False))
        self.addCleanup(application.state.database.dispose)
        with TestClient(application, base_url="http://127.0.0.1") as client: self.assert_database_error(client)
        with self._admin.connect() as connection:
            self.assertEqual(connection.scalar(text("SELECT count(*) FROM pg_database WHERE datname=:name"), {"name":missing}), 0)

    def test_wrong_revision_is_a_failure_without_implicit_upgrade(self):
        with self.connection() as connection: connection.exec_driver_sql("UPDATE alembic_version SET version_num='unexpected'")
        self.assert_database_error(self.client)
        with self.connection() as connection:
            self.assertEqual(connection.scalar(text("SELECT version_num FROM alembic_version")), "unexpected")

    def test_unmigrated_database_is_not_provisioned_by_construction_or_requests(self):
        with self.connection() as connection:
            config = Config(str(ROOT / "alembic.ini"))
            config.attributes["connection"] = connection
            command.downgrade(config, "base")
        self.assert_database_error(self.client)
        with self.connection() as connection: self.assertEqual(inspect(connection).get_table_names(), ["alembic_version"])

    def test_invalid_stored_model_is_a_sanitized_database_error(self):
        with self.connection() as connection: connection.exec_driver_sql("UPDATE projects SET name='   '")
        self.assert_database_error(self.client)

    def test_reads_preserve_application_records_and_schema(self):
        before = self.projects.list()
        with self.connection() as connection: tables = inspect(connection).get_table_names()
        for _ in range(3):
            self.assertEqual(self.client.get("/api/projects").status_code, 200)
            self.assertEqual(self.client.get(f"/api/projects/{self.project.uid}").status_code, 200)
        self.assertEqual(self.projects.list(), before)
        with self.connection() as connection: self.assertEqual(inspect(connection).get_table_names(), tables)

    def test_readonly_metadata_scope_rejects_an_actual_write(self):
        def illegal_write(repository):
            with operation(repository._session): repository._session.execute(text("UPDATE projects SET name='Rejected'"))
            return ()
        with patch.object(ProjectRepository, "list", illegal_write): self.assertEqual(self.client.get("/api/projects").status_code, 503)
        self.assertEqual(self.projects.get(self.project.uid), self.project)

    def test_sqlite_and_memory_runtime_selection_are_rejected(self):
        for configuration in (":memory:", "sqlite:///test.sqlite3", "postgresql://owner@localhost/lighthousedb"):
            with self.assertRaises(ValueError): create_app(configuration)

    def test_general_writes_remain_absent_and_registration_requires_protection(self):
        self.assertEqual(self.client.post("/api/projects", json={}).status_code, 403)
        for method in ("PUT", "PATCH", "DELETE"):
            self.assertEqual(self.client.request(method, "/api/projects").status_code, 405)
            self.assertEqual(self.client.request(method, f"/api/projects/{self.project.uid}").status_code, 405)

    def test_local_cors_allowlist_and_host_validation(self):
        response = self.client.get("/api/projects", headers={"Origin":"http://localhost:1420"})
        self.assertEqual(response.headers["access-control-allow-origin"], "http://localhost:1420")
        self.assertNotIn("access-control-allow-origin", self.client.get("/api/projects", headers={"Origin":"https://evil.example"}).headers)
        self.assertEqual(self.client.get("/api/projects", headers={"Host":"evil.example"}).status_code, 400)

    def test_request_scopes_are_owned_and_closed_on_one_worker(self):
        observed = []
        original = Database.open
        @contextmanager
        def traced(database):
            with original(database) as scope:
                owner = threading.get_ident()
                observed.append(scope)
                try: yield scope
                finally:
                    self.assertEqual(threading.get_ident(), owner)
                    self.assertEqual(scope.transactions._thread, owner)
                    self.assertFalse(scope.projects._session.in_transaction())
        with patch.object(Database, "open", traced), ThreadPoolExecutor(max_workers=4) as pool:
            statuses = list(pool.map(lambda _: self.client.get("/api/projects").status_code, range(8)))
        self.assertEqual(statuses, [200]*8)
        self.assertEqual(len({id(scope.projects._session) for scope in observed}), 8)
        self.assertEqual(self.application.state.database.engine.pool.checkedout(), 0)
