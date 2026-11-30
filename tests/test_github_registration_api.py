"""Actual local API/database with deterministic GitHub and protected-store fakes."""

import asyncio
import json
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from fastapi.testclient import TestClient

from src.backend.infrastructure.adapters.sqlite.sqlite_adapter import SQLiteAdapter
from src.backend.infrastructure.database.github_authorization_db import GithubAuthorizationDB
from src.backend.infrastructure.database.project_db import ProjectDB
from src.backend.infrastructure.database.repo_account_db import RepoAccountDB
from src.backend.services.api.github_api import GithubRequestBoundary
from src.backend.services.api.project_api import create_app
from src.backend.services.github_authorization import GithubAuthorizationService
from src.backend.services.account_authorization import AccountAuthorizationService
from src.backend.services.repository_discovery import RepositoryDiscoveryService
from src.backend.services.repo_account_registration import RepoAccountRegistrationService
from src.backend.services.project_service import ProjectService
from tests.project_fixtures import ACCOUNT_ID, provision_owner
from src.backend.services.models.repo_account import RepoAccountModel
from tests.github_fakes import Clock, Provider, Store, Timer


class GithubApiTests(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "lighthouse.sqlite3"
        with closing(SQLiteAdapter(self.path)) as adapter:
            self.preserved_account = RepoAccountModel.model_validate(provision_owner(adapter))
            self.project = ProjectService(ProjectDB(adapter)).create(repo_account_uid=ACCOUNT_ID, github_repository_id=101, name="Preserved", description="Original", github_repository="example/repo")
            RepoAccountDB(adapter)
            GithubAuthorizationDB(adapter)
        self.clock, self.store = Clock(), Store()
        self.provider = Provider(self.clock)
        self.auth = GithubAuthorizationService(self.provider, self.store, now=self.clock, timer_factory=Timer)
        self.registration = RepoAccountRegistrationService(self.auth, self.store, now=self.clock)
        self.access = AccountAuthorizationService(self.provider, self.store, now=self.clock)
        self.client = TestClient(create_app(self.path, authorization=self.auth, registration=self.registration, account_authorization=self.access, discovery=RepositoryDiscoveryService(self.access, self.provider, monotonic=self.clock)), base_url="http://127.0.0.1", headers={"Origin": "http://tauri.localhost"})
        self.addCleanup(self.client.close)
        config = self.client.get("/api/github/configuration")
        self.assertEqual(config.status_code, 200)
        self.csrf = config.json()["csrf_token"]
        self.client.headers["X-Lighthouse-CSRF"] = self.csrf

    def authorized(self):
        response = self.client.post("/api/github/authorizations", json={})
        self.assertEqual(response.status_code, 200)
        attempt = response.json()["attempt_id"]
        self.clock.advance(5)
        response = self.client.post(f"/api/github/authorizations/{attempt}/poll", json={})
        self.assertEqual(response.json()["status"], "authorized")
        candidates = self.client.get(f"/api/github/authorizations/{attempt}/candidates").json()["candidates"]
        return attempt, candidates

    def test_registration_persists_metadata_binding_and_protected_credentials_not_secrets_in_sql_or_response(self):
        attempt, candidates = self.authorized()
        response = self.client.post(f"/api/github/authorizations/{attempt}/registration", json={"candidate_id": candidates[1]["candidate_id"], "label": " Team "})
        self.assertEqual(response.status_code, 200)
        record = response.json()["account"]
        self.assertEqual((record["github_id"], record["login"], record["label"]), (200, "synthetic-org", "Team"))
        self.assertEqual(self.client.get("/api/repo-accounts").json(), [self.preserved_account.model_dump(mode="json"), record])
        self.assertEqual(self.client.get("/api/projects").json(), [self.project.model_dump(mode="json")])
        with closing(SQLiteAdapter(self.path, read_only=True)) as adapter:
            binding = GithubAuthorizationDB(adapter, initialize_schema=False).get(UUID(record["uid"]))
        self.assertEqual((binding.github_user_id, binding.installation_id), (10, 22))
        self.assertEqual(self.store.get(binding.credential_key), self.provider.tokens)
        self.assertNotIn(b"fixture-access-secret", self.path.read_bytes())
        self.assertNotIn(b"fixture-refresh-secret", self.path.read_bytes())
        self.assertNotIn("fixture-access-secret", response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_duplicate_is_clear_and_metadata_is_preserved(self):
        saved = []
        for label in ("Original", "Attempted overwrite"):
            attempt, candidates = self.authorized()
            response = self.client.post(f"/api/github/authorizations/{attempt}/registration", json={"candidate_id": candidates[0]["candidate_id"], "label": label})
            self.assertEqual(response.status_code, 200)
            saved.append(response.json())
        self.assertFalse(saved[0]["already_registered"])
        self.assertTrue(saved[1]["already_registered"])
        self.assertEqual(saved[0]["account"], saved[1]["account"])
        self.assertEqual(len(self.store.records), 1)

    def test_forged_identity_fields_and_candidates_are_rejected(self):
        attempt, candidates = self.authorized()
        for data in ({"candidate_id": "x" * 32, "label": ""}, {"candidate_id": candidates[0]["candidate_id"], "github_id": 999, "login": "forged", "account_type": "user"}):
            response = self.client.post(f"/api/github/authorizations/{attempt}/registration", json=data)
            self.assertIn(response.status_code, (409, 422))
        self.assertEqual(self.client.get("/api/repo-accounts").json(), [self.preserved_account.model_dump(mode="json")])

    def test_cancel_and_expiration_prevent_registration(self):
        attempt, candidates = self.authorized()
        self.assertEqual(self.client.post(f"/api/github/authorizations/{attempt}/cancel", json={}).json()["status"], "cancelled")
        self.assertEqual(self.client.post(f"/api/github/authorizations/{attempt}/registration", json={"candidate_id": candidates[0]["candidate_id"]}).status_code, 410)
        attempt, candidates = self.authorized()
        self.clock.advance(901)
        self.assertEqual(self.client.post(f"/api/github/authorizations/{attempt}/registration", json={"candidate_id": candidates[0]["candidate_id"]}).status_code, 410)

    def test_browser_same_origin_get_without_origin_keeps_csrf_requirement(self):
        attempt, _ = self.authorized()
        headers = {"Sec-Fetch-Site": "same-origin", "X-Lighthouse-CSRF": self.csrf}
        with TestClient(self.client.app, base_url="http://127.0.0.1") as client:
            for route in (f"/api/github/authorizations/{attempt}", f"/api/github/authorizations/{attempt}/candidates"):
                self.assertEqual(client.get(route, headers=headers).status_code, 200)
                self.assertEqual(client.get(route, headers={"Sec-Fetch-Site": "same-origin"}).status_code, 403)

    def test_cross_site_missing_origin_and_bad_csrf_cannot_change_provider_or_database(self):
        for headers in ({"Origin": "https://untrusted.example", "X-Lighthouse-CSRF": self.csrf}, {"Origin": "null", "X-Lighthouse-CSRF": self.csrf}, {"Origin": "http://tauri.localhost", "X-Lighthouse-CSRF": "wrong"}, {"X-Lighthouse-CSRF": self.csrf}, {"Origin": "http://tauri.localhost", "X-Lighthouse-CSRF": b"\xe9"}):
            with TestClient(self.client.app, base_url="http://127.0.0.1") as client:
                response = client.post("/api/github/authorizations", json={}, headers=headers)
                self.assertEqual(response.status_code, 403)
                if headers.get("Origin") == "http://tauri.localhost":
                    self.assertEqual(response.headers["access-control-allow-origin"], "http://tauri.localhost")
        self.assertEqual(self.auth._attempts, {})

    def test_bootstrap_cannot_be_read_cross_site_and_mutations_require_json_and_size_bounds(self):
        with TestClient(self.client.app, base_url="http://127.0.0.1") as client:
            self.assertEqual(client.get("/api/github/configuration").status_code, 403)
            self.assertEqual(client.get("/api/github/configuration", headers={"Sec-Fetch-Site": "same-origin"}).status_code, 200)
        for content, content_type, expected in ((b"{}", "text/plain", 415), (b"x" * 4097, "application/json", 413)):
            response = self.client.post("/api/github/authorizations", content=content, headers={"Content-Type": content_type})
            self.assertEqual(response.status_code, expected)
            self.assertEqual(response.headers["access-control-allow-origin"], "http://tauri.localhost")
        self.assertEqual(self.client.post("/api/github/authorizations", json={"access_token": "fixture-private"}).json(), {"detail": "Invalid registration request."})

    def test_streamed_oversize_body_is_stopped_before_endpoint_even_without_content_length(self):
        reached, sent = [], []
        async def endpoint(scope, receive, send): reached.append(True)
        chunks = [{"type": "http.request", "body": b"x" * 3000, "more_body": True}, {"type": "http.request", "body": b"x" * 3000, "more_body": True}]
        async def receive(): return chunks.pop(0)
        async def send(message): sent.append(message)
        scope = {"type": "http", "method": "POST", "path": "/api/github/authorizations", "headers": [(b"origin", b"http://tauri.localhost"), (b"x-lighthouse-csrf", b"fixture-csrf"), (b"content-type", b"application/json")]}
        asyncio.run(GithubRequestBoundary(endpoint, csrf_token="fixture-csrf")(scope, receive, send))
        self.assertEqual(reached, [])
        self.assertEqual(sent[0]["status"], 413)

    def test_all_authorization_reads_and_mutations_require_the_local_session(self):
        attempt, candidates = self.authorized()
        routes = [("GET", f"/api/github/authorizations/{attempt}"), ("GET", f"/api/github/authorizations/{attempt}/candidates"), ("POST", f"/api/github/authorizations/{attempt}/poll"), ("POST", f"/api/github/authorizations/{attempt}/cancel"), ("POST", f"/api/github/authorizations/{attempt}/candidates/refresh"), ("POST", f"/api/github/authorizations/{attempt}/registration"), ("POST", f"/api/repo-accounts/{UUID(int=1)}/authorization/check")]
        with TestClient(self.client.app, base_url="http://127.0.0.1", headers={"Origin": "http://tauri.localhost"}) as client:
            for method, route in routes:
                with self.subTest(route=route): self.assertEqual(client.request(method, route, json={} if method == "POST" else None).status_code, 403)
        self.assertEqual(self.client.get("/api/repo-accounts").json(), [self.preserved_account.model_dump(mode="json")])

    def test_missing_schemas_or_database_are_never_created_by_registration(self):
        attempt, candidates = self.authorized()
        self.path.unlink()
        response = self.client.post(f"/api/github/authorizations/{attempt}/registration", json={"candidate_id": candidates[0]["candidate_id"]})
        self.assertEqual(response.status_code, 503)
        self.assertFalse(self.path.exists())
        self.assertEqual(self.store.records, {})

    def test_connection_status_requires_actual_provider_check_and_survives_metadata_reopen(self):
        attempt, candidates = self.authorized()
        record = self.client.post(f"/api/github/authorizations/{attempt}/registration", json={"candidate_id": candidates[0]["candidate_id"]}).json()["account"]
        route = f"/api/repo-accounts/{record['uid']}/authorization/check"
        self.assertEqual(self.client.post(route, json={}).json()["state"], "completed")
        self.store.records.clear()
        self.assertEqual(self.client.post(route, json={}).json()["state"], "attention")
        self.assertEqual(self.client.get(f"/api/repo-accounts/{record['uid']}").json(), record)


if __name__ == "__main__": unittest.main()
