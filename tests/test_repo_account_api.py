"""Verify metadata-only owner GETs against independently provisioned PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import inspect, text

from src.backend.services.models.repo_account import RepoAccountModel
from tests.postgres_fixtures import PostgresTestCase


class RepoAccountApiTests(PostgresTestCase):
    def setUp(self):
        super().setUp()
        self.saved_accounts = (
            RepoAccountModel.model_validate(self.owner(uid=UUID(int=2), github_id=9007199254740993, login="example-user", label="Personal")),
            RepoAccountModel.model_validate(self.owner(uid=UUID(int=3), github_id=2**63-1, login="example-org", account_type="organization")),
        )
        self.project = self.projects.create(repo_account_uid=self.saved_accounts[0].uid, github_repository_id=101,
            name="Existing", description="Preserved", github_repository="example-user/repo")
        self.application = self.app()
        self.client = TestClient(self.application, base_url="http://127.0.0.1")
        self.addCleanup(self.client.close)

    def test_list_and_get_return_actual_models_with_exact_github_ids(self):
        response = self.client.get("/api/repo-accounts")
        self.assertEqual(response.status_code, 200)
        self.assertEqual({row["uid"]:row for row in response.json()}, {str(row.uid):row.model_dump(mode="json") for row in self.saved_accounts})
        self.assertEqual(response.headers["cache-control"], "no-store")
        for account in self.saved_accounts:
            response = self.client.get(f"/api/repo-accounts/{account.uid}")
            self.assertEqual(response.json(), account.model_dump(mode="json"))
            self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(self.client.get("/api/projects").json(), [self.project.model_dump(mode="json")])

    def test_missing_and_malformed_uuid(self):
        self.assertEqual(self.client.get(f"/api/repo-accounts/{UUID(int=1)}").status_code, 404)
        self.assertEqual(self.client.get("/api/repo-accounts/broken-uid").status_code, 422)

    def test_initialized_empty_tables_are_empty(self):
        with self.connection() as connection:
            connection.exec_driver_sql("DELETE FROM projects")
            connection.exec_driver_sql("DELETE FROM repo_accounts")
        self.assertEqual(self.client.get("/api/repo-accounts").json(), [])

    def test_missing_table_does_not_get_created(self):
        with self.connection() as connection: connection.exec_driver_sql("DROP TABLE repo_accounts CASCADE")
        self.assertEqual(self.client.get("/api/repo-accounts").status_code, 503)
        with self.connection() as connection: self.assertNotIn("repo_accounts", inspect(connection).get_table_names())

    def test_invalid_schema_revision_is_unavailable(self):
        with self.connection() as connection: connection.exec_driver_sql("UPDATE alembic_version SET version_num='unknown'")
        response = self.client.get("/api/repo-accounts")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"detail":"Repo Account database is unavailable or invalid."})

    def test_invalid_stored_values_are_sanitized(self):
        with self.connection() as connection: connection.exec_driver_sql("UPDATE repo_accounts SET login='   '")
        response = self.client.get("/api/repo-accounts")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("Traceback", response.text)

    def test_reads_preserve_owner_project_and_binding_records(self):
        before = self.accounts.list(), self.projects.list()
        for account in self.saved_accounts: self.assertEqual(self.client.get(f"/api/repo-accounts/{account.uid}").status_code, 200)
        self.assertEqual((self.accounts.list(), self.projects.list()), before)
        with self.connection() as connection: self.assertEqual(connection.scalar(text("SELECT count(*) FROM repo_account_authorizations")), 0)

    def test_mutation_methods_are_unavailable(self):
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            self.assertEqual(self.client.request(method, "/api/repo-accounts").status_code, 405)

    def test_concurrent_requests_have_independent_sessions(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            statuses = list(pool.map(lambda _: self.client.get("/api/repo-accounts").status_code, range(8)))
        self.assertEqual(statuses, [200]*8)
        self.assertEqual(self.application.state.database.engine.pool.checkedout(), 0)
