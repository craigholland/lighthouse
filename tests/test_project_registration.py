"""Fresh registration policy, actual protected HTTP and competing PostgreSQL writers."""

from tests.transaction_fakes import NoopTransactions

import asyncio
import json
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from pydantic import ValidationError

from src.backend.domain.errors.github import CredentialError, FlowError, ProviderError
from src.backend.domain.errors.project import DuplicateRepositoryError
from sqlalchemy import inspect, text
from sqlalchemy.exc import OperationalError
from src.backend.infrastructure.database.repositories.project_repository import ProjectRepository as PostgresProjectRepository
from src.backend.services.account_authorization import AccountAuthorizationService
from src.backend.services.api.github_api import GithubRequestBoundary
from src.backend.services.api.project_api import create_app
from src.backend.services.github_authorization import GithubAuthorizationService
from src.backend.services.models.project import ProjectUpdate
from src.backend.services.models.repository import ProjectRegistration
from src.backend.services.project_registration import ProjectRegistrationService
from src.backend.services.project_service import ProjectService
from src.backend.services.repo_account_registration import RepoAccountRegistrationService
from src.backend.services.repo_account_service import RepoAccountService
from src.backend.services.repository_discovery import RepositoryDiscoveryService
from tests.github_fakes import Accounts, Bindings, Clock, Provider, Store, Timer
from tests.test_project_service import MemoryProjectRepository
from tests.postgres_fixtures import PostgresTestCase


def register_account(clock, provider, store, accounts, bindings, *, transactions=None):
    attempts = GithubAuthorizationService(provider, store, now=clock, timer_factory=Timer)
    save = RepoAccountRegistrationService(attempts, store, now=clock)
    attempt = attempts.start()["attempt_id"]
    clock.advance(5)
    attempts.poll(attempt)
    return save.register(attempt, attempts.candidates(attempt)[0][0], "Fixture", accounts, bindings, transactions=transactions or NoopTransactions()).account


class ProjectRegistrationTests(unittest.TestCase):
    def setUp(self):
        self.clock, self.store = Clock(), Store()
        self.provider = Provider(self.clock)
        self.accounts = RepoAccountService(Accounts(), transactions=NoopTransactions())
        self.bindings = Bindings(self.accounts)
        self.account = register_account(self.clock, self.provider, self.store, self.accounts, self.bindings)
        self.access = AccountAuthorizationService(self.provider, self.store, now=self.clock)
        self.discovery = RepositoryDiscoveryService(self.access, self.provider, monotonic=self.clock)
        self.registration = ProjectRegistrationService(self.discovery, self.access)
        self.repository = MemoryProjectRepository()
        self.repository.accounts = {self.account.uid}
        self.projects = ProjectService(self.repository, transactions=NoopTransactions())
        self.input = ProjectRegistration(repo_account_uid=self.account.uid, github_repository_id=101, name=" My Project ", description=" User text \n")

    def save(self):
        return self.registration.register(self.input, self.accounts, self.bindings, self.projects, transactions=NoopTransactions())

    def test_canonical_creation_preserves_input_and_uses_fresh_renamed_repository(self):
        self.discovery.discover(self.account.uid, self.accounts, self.bindings, self.projects, transactions=NoopTransactions())
        self.provider.repository_rows = (replace(self.provider.repository_rows[0], name="renamed", full_name="new-login/renamed"),)
        with patch.object(self.projects, "create", wraps=self.projects.create) as canonical:
            saved = self.save()
        self.assertEqual(canonical.call_count, 1)
        self.assertEqual(len(self.provider.repository_calls), 2)
        self.assertEqual((saved.repo_account_uid, saved.github_repository_id, saved.github_repository), (self.account.uid, 101, "new-login/renamed"))
        self.assertEqual((saved.name, saved.description), ("My Project", " User text \n"))
        self.assertEqual(saved.uid.version, 4)
        self.assertNotEqual(saved.uid, self.account.uid)
        self.assertEqual(self.projects.get(saved.uid), saved)
        self.assertEqual(len(self.repository.added), 1)
        updated = self.projects.update(saved.uid, ProjectUpdate(name="Edited", description="Changed"))
        self.assertEqual((updated.uid, updated.repo_account_uid, updated.github_repository_id, updated.github_repository), (saved.uid, saved.repo_account_uid, 101, saved.github_repository))

    def test_selection_is_not_authority_after_archive_removal_or_transfer(self):
        original = self.provider.repository_rows
        self.discovery.discover(self.account.uid, self.accounts, self.bindings, self.projects, transactions=NoopTransactions())
        for rows, failure, code in (((replace(original[0], archived=True),), FlowError, "repository_archived"), ((), FlowError, "repository_inaccessible"), ((replace(original[0], github_owner_id=200),), ProviderError, "invalid_response")):
            self.provider.repository_rows = rows
            with self.subTest(rows=rows), self.assertRaises(failure) as raised:
                self.save()
            self.assertEqual(getattr(raised.exception, "code", getattr(raised.exception, "kind", None)), code)
        self.assertEqual(self.repository.projects, {})

    def test_no_client_fullname_or_invalid_native_external_identity(self):
        for extra in ({"github_repository": "forged/name"}, {"github_owner_id": 100}, {"access_token": "secret"}):
            with self.assertRaises(ValidationError): ProjectRegistration(**(self.input.model_dump() | extra))
        for uid in (True, "101", 1.5, 0, -1, 2**63):
            with self.subTest(uid=uid), self.assertRaises(ValidationError):
                ProjectRegistration(**(self.input.model_dump() | {"github_repository_id": uid}))

    def test_stale_binding_or_same_reference_rotated_generation_prevents_creation(self):
        binding = self.bindings.get(self.account.uid)
        def reconnect(): self.bindings.rows[self.account.uid] = replace(binding, credential_key=str(uuid4()))
        self.provider.on_repositories = reconnect
        with self.assertRaises(FlowError): self.save()
        self.bindings.rows[self.account.uid] = binding
        def rotate(): self.store.records[binding.credential_key] = replace(self.provider.tokens, access_token="new-generation")
        self.provider.on_repositories = rotate
        with self.assertRaises(FlowError): self.save()
        self.assertEqual(self.repository.projects, {})

    def test_final_generation_check_after_observation(self):
        observe = self.discovery.observe
        def stale(*args, **kwargs):
            result = observe(*args, **kwargs)
            self.bindings.rows[self.account.uid] = replace(result[0].binding, refresh_state="attention")
            return result
        with patch.object(self.discovery, "observe", side_effect=stale), self.assertRaises(FlowError): self.save()
        self.assertEqual(self.repository.projects, {})

    def test_duplicate_provider_storage_and_ambiguous_acknowledgement_are_not_false_success(self):
        first = self.save()
        with self.assertRaises(DuplicateRepositoryError): self.save()
        self.assertEqual(self.projects.list(), (first,))
        self.repository.projects.clear()
        add = self.repository.add
        def lost_ack(project):
            add(project)
            raise OSError("synthetic acknowledgement lost after write")
        self.repository.add = lost_ack
        with self.assertRaises(OSError): self.save()
        self.assertEqual(len(self.repository.projects), 1)
        self.provider.repository_error = ProviderError("unavailable")
        with self.assertRaises(ProviderError): self.save()
        self.provider.repository_error = None
        self.store.fail_get = True
        with self.assertRaises(CredentialError): self.save()


class ProjectRegistrationApiTests(PostgresTestCase):
    def setUp(self):
        super().setUp()
        self.clock, self.store = Clock(), Store()
        self.provider = Provider(self.clock)
        self.account = register_account(self.clock, self.provider, self.store, self.accounts, self.resources.bindings,
                                        transactions=self.resources.transactions)
        self.auth = GithubAuthorizationService(self.provider, self.store, now=self.clock, timer_factory=Timer)
        self.access = AccountAuthorizationService(self.provider, self.store, now=self.clock)
        self.discovery = RepositoryDiscoveryService(self.access, self.provider, monotonic=self.clock)
        self.app = self.app(authorization=self.auth, registration=RepoAccountRegistrationService(self.auth, self.store, now=self.clock), account_authorization=self.access, discovery=self.discovery)
        self.client = TestClient(self.app, base_url="http://127.0.0.1", headers={"Origin": "http://tauri.localhost"})
        self.addCleanup(self.client.close)
        self.client.headers["X-Lighthouse-CSRF"] = self.client.get("/api/github/configuration").json()["csrf_token"]
        self.route = f"/api/repo-accounts/{self.account.uid}/repositories"
        self.body = {"repo_account_uid": str(self.account.uid), "github_repository_id": "101", "name": "Chosen", "description": "Kept verbatim \n"}

    def snapshot(self):
        with self.connection() as connection:
            return tuple(tuple(connection.exec_driver_sql(f"SELECT * FROM {table} ORDER BY uid").fetchall())
                         for table in ("repo_accounts", "repo_account_authorizations", "projects"))

    def test_discovery_registration_readback_and_duplicate_response(self):
        response = self.client.post(self.route, json={})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["repositories"][0]["already_registered"])
        response = self.client.post("/api/projects", json=self.body)
        self.assertEqual(response.status_code, 201, response.text)
        saved = response.json()
        self.assertEqual(UUID(saved["uid"]).version, 4)
        self.assertEqual((saved["repo_account_uid"], saved["github_repository_id"], saved["github_repository"]), (str(self.account.uid), "101", "synthetic-user/sample"))
        self.assertEqual((saved["name"], saved["description"]), (self.body["name"], self.body["description"]))
        self.assertEqual(self.client.get(f"/api/projects/{saved['uid']}").json(), saved)
        self.assertEqual(self.client.get("/api/projects").json(), [saved])
        selection = self.client.post(self.route, json={}).json()["repositories"][0]
        self.assertEqual((selection["already_registered"], selection["project_uid"]), (True, saved["uid"]))
        duplicate = self.client.post("/api/projects", json=self.body)
        self.assertEqual((duplicate.status_code, duplicate.json()["code"]), (409, "duplicate_repository"))
        with self.resources.transactions.transaction():
            stored = self.resources.projects.get(UUID(saved["uid"]))
        self.assertEqual(type(stored.github_repository_id), int)
        for response in (response, duplicate):
            self.assertEqual(response.headers["cache-control"], "no-store")
            self.assertNotIn("fixture-access-secret", response.text)

    def test_owner_project_route_requires_exact_grant_and_audits_actual_write(self):
        import base64
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from src.backend.domain.owner_grant import OwnerOperation
        from src.backend.domain.owner_session import OwnerSession
        from src.backend.services.api.owner_api import configure_owner_api
        from src.backend.services.api.project_api import create_app
        from src.backend.services.owner_session_authority import digest_owner_bearer

        owner, installation, session, op = (uuid4() for _ in range(4))
        bearer = base64.urlsafe_b64encode(bytes(range(32))).decode().rstrip("=")
        raw = json.dumps(self.body, separators=(",", ":")).encode()
        bound = OwnerOperation.from_request(op, "POST", "/api/projects", raw)
        with self.connection() as connection:
            connection.execute(text("INSERT INTO public.owners (uid) VALUES (:uid)"), {"uid": owner})
            connection.execute(text("""
                INSERT INTO public.installation_security (uid, owner_uid, authority_epoch, mode)
                VALUES (:uid, :owner, 1, 'ready')
            """), {"uid": installation, "owner": owner})
        with self.resources.transactions.transaction():
            identity = self.resources.owner_security.current_database()
            now = self.resources.owner_sessions.now()
            self.resources.owner_sessions.replace(
                OwnerSession(session, owner, 1, now, now), digest_owner_bearer(bearer),
            )
        def verified_grant(operation):
            with self.connection() as connection:
                connection.execute(text("""
                    INSERT INTO public.owner_grants
                    (uid, operation_uid, session_uid, epoch, method, path, body_digest,
                     challenge, issued_at, expires_at, attempted_at, verified_at)
                    VALUES (:uid, :operation, :session, 1, 'POST', '/api/projects', :digest,
                            :challenge, now(), now() + interval '2 minutes', now(), now())
                """), {"uid": uuid4(), "operation": operation.uid, "session": session,
                        "digest": operation.body_digest, "challenge": bytes(32)})

        verified_grant(bound)
        with TemporaryDirectory() as directory:
            control = Path(directory) / "control.json"
            control.write_text(json.dumps({
                "version": 1, "mode": "ready", "initialized": True,
                "installation_uid": str(installation), "owner_uid": str(owner),
                "authority_epoch": 1, "recovery_code_uid": str(uuid4()),
                "recovery_code_verifier": "a" * 64, "pending_operation_uid": None,
                "pending_authority_epoch": None, "database": {
                    "system_identifier": identity.system_identifier,
                    "database_oid": identity.database_oid,
                },
            }), encoding="utf-8")
            application = create_app(
                self.url, authorization=self.auth,
                registration=RepoAccountRegistrationService(self.auth, self.store, now=self.clock),
                account_authorization=self.access, discovery=self.discovery,
            )
            configure_owner_api(application, control)
            headers = {
                "Origin": "https://tauri.localhost", "Authorization": "Bearer " + bearer,
                "Content-Type": "application/json", "X-Lighthouse-Operation": str(op),
            }
            with TestClient(application, base_url="https://127.0.0.1", headers=headers) as native:
                native.headers["X-Lighthouse-CSRF"] = native.get("/api/github/configuration").json()["csrf_token"]
                changed = native.post("/api/projects", content=raw + b" ")
                self.assertEqual(changed.status_code, 401, changed.text)
                self.assertEqual(self.provider.repository_calls, [])
                response = native.post("/api/projects", content=raw)
                self.assertEqual(response.status_code, 201, response.text)
                seen = self.provider.repository_calls[:]
                self.assertEqual(native.post("/api/projects", content=raw).status_code, 409)
                self.assertEqual(self.provider.repository_calls, seen)
                next_uid = uuid4()
                other_body = json.dumps(self.body | {"github_repository_id": "102"}).encode()
                verified_grant(OwnerOperation.from_request(next_uid, "POST", "/api/projects", other_body))
                self.provider.repository_rows = (
                    replace(self.provider.repository_rows[0], github_repository_id=102),
                )
                original = self.provider.repositories

                def revoke_during_observation(*args):
                    self.assertEqual(application.state.database.engine.pool.checkedout(), 0)
                    result = original(*args)
                    with self.connection() as connection:
                        connection.execute(text("""
                            UPDATE public.owner_sessions SET revoked_at = clock_timestamp()
                            WHERE uid = :uid
                        """), {"uid": session})
                    return result

                self.provider.repositories = revoke_during_observation
                denied = native.post("/api/projects", content=other_body,
                                     headers={"X-Lighthouse-Operation": str(next_uid)})
                self.assertEqual(denied.status_code, 401, denied.text)
        self.assertEqual(self.projects.list()[0].github_repository_id, 101)
        self.assertEqual(len(self.projects.list()), 1)
        with self.connection() as connection:
            audit = connection.execute(text("""
                SELECT kind, outcome FROM public.audit_events WHERE operation_uid = :uid
                ORDER BY occurred_at
            """), {"uid": op}).all()
            self.assertEqual([tuple(row) for row in audit], [
                ("grant_consumed", "admitted"), ("project_save", "succeeded"),
            ])

    def test_signed64_wire_precision_for_repo_and_owner_ids(self):
        for external_id in (2**53 + 1, 2**63 - 1):
            self.provider.repository_rows = (replace(self.provider.repository_rows[0], github_repository_id=external_id),)
            discovery = self.client.post(self.route, json={}).json()["repositories"][0]
            self.assertEqual(discovery["github_repository_id"], str(external_id))
            response = self.client.post("/api/projects", json=self.body | {"github_repository_id": str(external_id)})
            self.assertEqual(response.status_code, 201, response.text)
            self.assertEqual(response.json()["github_repository_id"], str(external_id))
            with self.connection() as connection:
                value = connection.execute(text("SELECT github_repository_id, pg_typeof(github_repository_id)::text FROM projects WHERE github_repository_id=:identity"), {"identity":external_id}).fetchone()
            self.assertEqual(tuple(value), (external_id, "bigint"))

    def test_every_new_endpoint_rejects_untrusted_origin_bad_csrf_and_host_before_io(self):
        before = self.snapshot()
        for route, body in ((self.route, {}), ("/api/projects", self.body)):
            for headers in ({}, {"Origin": "null"}, {"Origin": "https://evil.example"}, {"Origin": "http://tauri.localhost", "X-Lighthouse-CSRF": "bad"}, {"Sec-Fetch-Site": "same-origin", "X-Lighthouse-CSRF": self.client.headers["X-Lighthouse-CSRF"]}):
                with TestClient(self.app, base_url="http://127.0.0.1") as client:
                    response = client.post(route, json=body, headers=headers)
                    self.assertEqual(response.status_code, 403)
                    self.assertEqual(response.headers["cache-control"], "no-store")
            self.assertEqual(self.client.post(route, json=body, headers={"Host": "evil.example"}).status_code, 400)
        self.assertEqual(self.provider.repository_calls, [])
        self.assertEqual(self.snapshot(), before)

    def test_invalid_oversize_and_streamed_requests_are_bounded_and_sanitized(self):
        for route in (self.route, "/api/projects"):
            for content, media, status in ((b"{}", "text/plain", 415), (b"x"*4097, "application/json", 413), (b"{bad-json-secret", "application/json", 422)):
                response = self.client.post(route, content=content, headers={"Content-Type": media})
                self.assertEqual(response.status_code, status)
                self.assertNotIn("bad-json-secret", response.text)
                self.assertEqual(response.headers["cache-control"], "no-store")
            reached, sent = [], []
            async def endpoint(scope, receive, send): reached.append(True)
            chunks = [{"type": "http.request", "body": b"x"*3000, "more_body": True}, {"type": "http.request", "body": b"x"*3000, "more_body": False}]
            async def receive(): return chunks.pop(0)
            async def send(message): sent.append(message)
            scope = {"type": "http", "method": "POST", "path": route, "headers": [(b"origin", b"http://tauri.localhost"), (b"x-lighthouse-csrf", b"fixture"), (b"content-type", b"application/json")]}
            asyncio.run(GithubRequestBoundary(endpoint, csrf_token="fixture")(scope, receive, send))
            self.assertEqual((reached, sent[0]["status"]), ([], 413))
        self.assertEqual(self.provider.repository_calls, [])

    def test_input_rejects_forgery_missing_fields_and_noncanonical_external_id(self):
        bad = [self.body | {"github_repository": "forged/secret"}, self.body | {"owner_id": 100}, self.body | {"name": "   "}, self.body | {"description": None}]
        bad += [{key: value for key, value in self.body.items() if key != missing} for missing in self.body]
        bad += [self.body | {"github_repository_id": value} for value in (101, True, 101.0, None, "01", "0", "-1", "1e2", " 101", "101\n", str(2**63))]
        for body in bad:
            with self.subTest(body=body):
                response = self.client.post("/api/projects", json=body)
                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json(), {"detail": "Invalid registration request."})
        self.assertEqual(self.client.post(self.route, json={"token": "secret"}).status_code, 422)
        self.assertEqual(self.client.post("/api/repo-accounts/not-a-uuid/repositories", json={}).status_code, 422)
        self.assertEqual(self.provider.repository_calls, [])

    def test_empty_and_precise_flow_provider_vault_failure_classes(self):
        self.provider.repository_rows = ()
        self.assertEqual(self.client.post(self.route, json={}).json(), {"repositories": []})
        response = self.client.post("/api/projects", json=self.body)
        self.assertEqual((response.status_code, response.json()["code"]), (404, "repository_inaccessible"))
        self.provider.repository_rows = (replace(Provider(self.clock).repository_rows[0], archived=True),)
        response = self.client.post("/api/projects", json=self.body)
        self.assertEqual((response.status_code, response.json()["code"]), (409, "repository_archived"))
        self.assertEqual(self.client.post(f"/api/repo-accounts/{uuid4()}/repositories", json={}).status_code, 404)
        for kind, status, code in (("unavailable", 503, "provider_unavailable"), ("invalid_response", 503, "provider_invalid_response"), ("rate_limited", 503, "provider_rate_limited"), ("revoked", 409, "authorization_unusable"), ("denied", 409, "authorization_unusable")):
            self.provider.repository_error = ProviderError(kind, 123)
            for route, body in ((self.route, {}), ("/api/projects", self.body)):
                response = self.client.post(route, json=body)
                self.assertEqual((response.status_code, response.json()["code"]), (status, code))
                if kind == "rate_limited": self.assertEqual(response.headers["retry-after"], "123")
                self.assertEqual(response.headers["cache-control"], "no-store")
        self.provider.repository_error = None
        self.store.fail_get = True
        self.assertEqual(self.client.post(self.route, json={}).json()["code"], "credential_storage_unavailable")

    def test_missing_binding_changed_installation_and_provider_owner_scope(self):
        with self.resources.transactions.transaction(): binding = self.resources.bindings.get(self.account.uid)
        with self.connection() as connection: connection.exec_driver_sql("DELETE FROM repo_account_authorizations")
        response = self.client.post(self.route, json={})
        self.assertEqual((response.status_code, response.json()["code"]), (409, "authorization_missing"))
        with self.resources.transactions.transaction(): self.resources.bindings.save(binding)
        self.provider.installations = (replace(self.provider.installations[0], installation_id=999),)
        self.assertEqual(self.client.post(self.route, json={}).json()["code"], "reconnect")
        self.provider.installations = Provider(self.clock).installations
        self.provider.repository_rows = (replace(self.provider.repository_rows[0], github_owner_id=200),)
        response = self.client.post("/api/projects", json=self.body)
        self.assertEqual((response.status_code, response.json()["code"]), (503, "provider_invalid_response"))

    def test_database_failure_and_commit_then_raise_never_claim_success_or_retry(self):
        original = PostgresProjectRepository.add
        dialect = self.app.state.database.engine.dialect
        commit = dialect.do_commit
        calls = []
        armed = []
        def flush(repository, project):
            calls.append(project.uid)
            original(repository, project)
            armed.append(True)
        def lost_ack(connection):
            commit(connection)
            if armed:
                armed.clear()
                raise OperationalError("", {}, RuntimeError("private-machine-path synthetic acknowledgement lost"))
        with patch.object(PostgresProjectRepository, "add", flush), patch.object(dialect, "do_commit", lost_ack):
            response = self.client.post("/api/projects", json=self.body)
        self.assertEqual((response.status_code, response.json()["code"]), (503, "storage_unavailable"))
        self.assertNotIn("private-machine-path", response.text)
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(self.client.get("/api/projects").json()), 1)
        with self.connection() as connection: connection.exec_driver_sql("DROP TABLE repo_accounts CASCADE")
        response = self.client.post(self.route, json={})
        self.assertEqual((response.status_code, response.json()["code"]), (503, "storage_unavailable"))
        with self.connection() as connection: self.assertNotIn("repo_accounts", inspect(connection).get_table_names())

    def test_two_concurrent_requests_commit_only_one_project_and_other_is_duplicate(self):
        barrier = threading.Barrier(2)
        self.provider.on_repositories = lambda: barrier.wait(timeout=10)
        def save():
            client = TestClient(self.app, base_url="http://127.0.0.1", headers=dict(self.client.headers))
            try:
                response = client.post("/api/projects", json=self.body)
                return response.status_code, response.json()
            finally:
                client.close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: save(), range(2)))
        self.assertEqual(sorted(status for status, _ in results), [201, 409], results)
        winner = next(body for status, body in results if status == 201)
        loser = next(body for status, body in results if status == 409)
        self.assertEqual(loser["code"], "duplicate_repository")
        rows = self.client.get("/api/projects").json()
        self.assertEqual(rows, [winner])
        self.assertEqual((rows[0]["repo_account_uid"], rows[0]["github_repository_id"]), (str(self.account.uid), "101"))

    def test_failed_trigger_rolls_back_project_and_database_side_effects(self):
        with self.connection() as connection:
            connection.exec_driver_sql("CREATE TABLE witness(value TEXT)")
            connection.exec_driver_sql("CREATE FUNCTION reject_project() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN INSERT INTO witness VALUES ('unexpected'); RAISE EXCEPTION 'controlled storage failure'; RETURN NEW; END $$")
            connection.exec_driver_sql("CREATE TRIGGER changed AFTER INSERT ON projects FOR EACH ROW EXECUTE FUNCTION reject_project()")
        response = self.client.post("/api/projects", json=self.body)
        self.assertEqual((response.status_code, response.json()["code"]), (503, "storage_unavailable"))
        with self.connection() as connection:
            self.assertEqual(connection.scalar(text("SELECT count(*) FROM projects")), 0)
            self.assertEqual(connection.scalar(text("SELECT count(*) FROM witness")), 0)

    def test_metadata_reads_remain_unprotected_nonmodifying_and_general_writes_absent(self):
        before = self.snapshot()
        with TestClient(self.app, base_url="http://127.0.0.1") as client:
            for route in ("/api/projects", "/api/repo-accounts", f"/api/repo-accounts/{self.account.uid}"):
                self.assertEqual(client.get(route).status_code, 200)
            self.assertEqual(client.get(self.route).status_code, 403)
            for method in ("PUT", "PATCH", "DELETE"):
                self.assertEqual(client.request(method, "/api/projects").status_code, 405)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.provider.repository_calls, [])
