"""Exercise Registry integration with PostgreSQL 17 and synthetic Owner credentials."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from time import monotonic, sleep
import base64
import json
import os
import unittest
from secrets import token_urlsafe
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import UUID, uuid4

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError

from src.backend.domain.errors.runtime_presence import RuntimeIntegrationConflictError
from src.backend.domain.owner_audit import AuditEventKind, AuditTarget
from src.backend.domain.owner_grant import OwnerOperation
from src.backend.domain.owner_session import OwnerSession
from src.backend.infrastructure.adapters.owner_control import ProtectedOwnerControlFile
from src.backend.infrastructure.database.sqlalchemy.session import Database
from src.backend.services.api.owner_api import configure_owner_api
from src.backend.services.api.project_api import create_app
from src.backend.services.api.runtime_app import create_runtime_app
from src.backend.services.api.runtime_owner_api import RuntimeOwnerHttp
from src.backend.services.models.runtime_integration import BindRuntimeIntegration
from src.backend.services.models.runtime_sessions import decode_256
from src.backend.services.runtime_integration import RuntimeIntegrations
from src.backend.services.owner_session_authority import digest_owner_bearer
from tests.postgres_fixtures import ROOT, PostgresTestCase
from tests import test_owner_webauthn as synthetic
from tests.test_machine_leaf import _issue, _name


@unittest.skipUnless(os.getenv("LIGHTHOUSE_TEST_OWNER_RUNTIME") == "1", "requires disposable runtime role")
class RegistryPostgresTests(PostgresTestCase):
    """Use the normal app middleware and real PostgreSQL against isolated records."""

    def setUp(self):
        super().setUp()
        self.authenticator = synthetic.OwnerWebAuthnTests()
        self.authenticator.setUp()
        self.owner_uid, self.installation = self.authenticator.uid, uuid4()
        self.bearer = token_urlsafe(32)
        self.count = 0
        runtime_url = make_url(self.url).set(username="lighthouse_runtime")
        self.runtime = Database(runtime_url)
        self.addCleanup(self.runtime.dispose)
        entry = self.authenticator.register()
        with self.connection() as db:
            db.execute(text("INSERT INTO owners (uid) VALUES (:uid)"), {"uid": self.owner_uid})
            db.execute(text("""
                INSERT INTO installation_security (uid, owner_uid, authority_epoch, mode) VALUES (:i, :o, 1, 'ready')
            """), {"i": self.installation, "o": self.owner_uid})
            db.execute(text("""
                INSERT INTO owner_authenticators (uid, owner_uid, credential_id, public_key, sign_count)
                VALUES (:uid, :o, :cid, :pk, 0)
            """), {"uid": uuid4(), "o": self.owner_uid, "cid": entry.credential_id, "pk": entry.public_key})
        with self.runtime.open() as scope, scope.transactions.transaction():
            now = scope.owner_sessions.now()
            measured = scope.owner_security.current_database()
            self.session = OwnerSession(uuid4(), self.owner_uid, 1, now, now)
            scope.owner_sessions.replace(self.session, digest_owner_bearer(self.bearer))
        temporary = TemporaryDirectory(prefix="lighthouse-registry-tests-")
        self.addCleanup(temporary.cleanup)
        self.control = Path(temporary.name) / "control.json"
        self.ready = {
            "version": 1, "installation_uid": str(self.installation), "owner_uid": str(self.owner_uid),
            "authority_epoch": 1, "initialized": True, "recovery_code_uid": str(uuid4()),
            "recovery_code_verifier": "ab" * 32, "database": {
                "system_identifier": measured.system_identifier, "database_oid": measured.database_oid,
            },
            "mode": "ready", "pending_operation_uid": None, "pending_authority_epoch": None,
        }
        self.control.write_text(json.dumps(self.ready), encoding="utf-8")
        app = create_app(runtime_url.render_as_string(hide_password=False))
        configure_owner_api(app, self.control)
        self.addCleanup(app.state.database.dispose)
        self.client = TestClient(app, base_url="https://127.0.0.1")
        self.addCleanup(self.client.close)
        self.headers = {"Origin": "https://tauri.localhost", "Authorization": "Bearer " + self.bearer}
        bootstrap = self.client.get("/api/github/configuration", headers=self.headers)
        self.assertEqual(bootstrap.status_code, 200)
        self.headers["X-Lighthouse-CSRF"] = bootstrap.json()["csrf_token"]

    def approve(self, path, body):
        operation = str(uuid4())
        envelope = {"operation_uid": operation, "method": "POST", "path": path,
                    "body_digest": synthetic._encoded(sha256(body).digest())}
        response = self.client.post("/api/owner/fresh/begin", headers=self.headers, json=envelope)
        self.assertEqual(response.status_code, 200)
        self.authenticator.challenge = base64.urlsafe_b64decode(response.json()["options"]["challenge"] + "=")
        self.count += 1
        response = self.client.post("/api/owner/fresh/finish", headers=self.headers, json=envelope | {
            "credential_id": synthetic._encoded(self.authenticator.id),
            "credential": json.loads(self.authenticator.assertion(count=self.count)),
        })
        self.assertEqual(response.status_code, 200)
        return dict(self.headers, **{"X-Lighthouse-Operation": operation, "Content-Type": "application/json"})

    def mutate(self, path, data, expected=200):
        body = json.dumps(data, separators=(",", ":")).encode()
        headers = self.approve(path, body)
        response = self.client.post(path, headers=headers, content=body)
        self.assertEqual(response.status_code, expected, response.text)
        return response.json(), headers["X-Lighthouse-Operation"]

    def inventory(self, path):
        response = self.client.get(path, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        return response.json()

    def new_session(self):
        """Start a fresh fixture Owner Session without weakening the grant budget."""
        self.bearer = token_urlsafe(32)
        with self.runtime.open() as scope, scope.transactions.transaction():
            now = scope.owner_sessions.now()
            self.session = OwnerSession(uuid4(), self.owner_uid, 1, now, now)
            scope.owner_sessions.replace(self.session, digest_owner_bearer(self.bearer))
        self.headers["Authorization"] = "Bearer " + self.bearer

    def graph(self):
        agent, _ = self.mutate("/api/agents", {"name": "Agent"})
        runtime, _ = self.mutate(f"/api/agents/{agent['uid']}/runtimes", {"name": "Role"})
        machine, _ = self.mutate("/api/machines", {"name": "Untrusted host", "operating_system": "Windows"})
        history = f"/api/runtimes/{runtime['uid']}/machine-associations"
        association, _ = self.mutate(history, {"machine_uid": machine["uid"]})
        return agent, runtime, machine, history, association

    def test_exact_fenced_route_and_held_restore_do_not_touch_idle_activity(self):
        path, body = "/api/agents", b'{"name":"A"}'
        self.assertEqual(self.client.get(path).status_code, 401)
        self.assertEqual(self.client.get(path, headers={"X-Lighthouse-Owner": str(self.owner_uid)}).status_code, 401)
        self.assertEqual(self.client.get(path, headers={"Authorization": "Bearer " + token_urlsafe(32)}).status_code, 401)
        self.assertEqual(self.client.post(path, headers=self.headers, json={"name": "No grant"}).status_code, 401)
        headers = self.approve(path, body)
        self.assertEqual(self.client.post(path, headers={k: v for k, v in headers.items()
                                                         if k != "X-Lighthouse-CSRF"}, content=body).status_code, 403)
        self.assertEqual(self.client.post(path + "?a=1", headers=headers, content=body).status_code, 401)
        self.assertEqual(self.client.post(path, headers=headers, content=body+b" ").status_code, 401)
        self.assertEqual(self.client.post(path, headers=headers, content=body).status_code, 200)
        self.assertEqual(self.client.post(path, headers=headers, content=body).status_code, 409)
        self.assertEqual(len(self.inventory(path)), 1)
        with self.runtime.open() as scope, scope.transactions.transaction(read_only=True):
            self.assertEqual(scope.owner_sessions.by_verifier(digest_owner_bearer(self.bearer)).last_activity_at,
                             self.session.last_activity_at)
        self.control.write_text(json.dumps(self.ready | {"mode": "recovery_required"}))
        self.assertEqual(self.client.get(path, headers=self.headers).status_code, 503)
        self.assertEqual(self.client.post(path, headers=headers, content=body).status_code, 503)


    def test_runtime_integration_binding_uses_fresh_owner_and_exact_previous_revision(self):
        """Bind/rebind in actual PostgreSQL; preserve the existing authentication key graph."""
        agent, runtime, _, _, _ = self.graph()
        runtime_uid = UUID(runtime["uid"])
        path = f"/api/runtimes/{runtime_uid}/integration"
        public = {
            "adapter_id": "codex",
            "adapter_version": "test",
            "protocol_profile_digest": "1" * 64,
            "configuration_fingerprint": "2" * 64,
            "environment_uid": str(uuid4()),
            "context_id": "synthetic-context",
        }

        def binding(expected, selection):
            command = {"expected_integration_uid": expected, "selection": selection}
            payload = json.dumps(command, separators=(",", ":")).encode()
            # Register only the proposed test path for genuine synthetic Owner
            # WebAuthn, without mounting a Pass 4 application route prematurely.
            with patch("src.backend.services.api.owner_api.is_fenced_write", lambda candidate: candidate == path):
                headers = self.approve(path, payload)
            operation_uid = UUID(headers["X-Lighthouse-Operation"])
            operation = OwnerOperation.from_request(operation_uid, "POST", path, payload)
            with self.runtime.open() as scope:
                admission = self.client.app.state.owner_write_api.admit_write(
                    scope, self.bearer, operation, AuditEventKind.RUNTIME_INTEGRATION_BIND,
                    AuditTarget.RUNTIME_INTEGRATION,
                )
                service = RuntimeIntegrations(scope.runtime_integrations, scope.registry,
                                              scope.runtime_sessions, scope.transactions)
                return service.bind(runtime_uid, BindRuntimeIntegration.model_validate(command), admission)

        first = binding(None, public)
        self.assertEqual(str(first.agent_uid), agent["uid"])
        self.assertIsNone(first.closed_at)
        with self.assertRaises(RuntimeIntegrationConflictError):
            binding(None, public | {"context_id": "stale"})
        second = binding(str(first.uid), public | {"context_id": "replacement-context"})
        self.assertNotEqual(first.uid, second.uid)
        with self.runtime.open() as scope, scope.transactions.transaction(read_only=True):
            self.assertEqual(scope.runtime_integrations.current(runtime_uid, lock=False).uid, second.uid)
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_integrations")), 2)
            self.assertEqual(db.scalar(text("SELECT closed_at FROM runtime_integrations WHERE uid=:uid"),
                                       {"uid": first.uid}), second.bound_at)
            self.assertEqual(db.scalar(text("SELECT fence_counter FROM agent_runtimes WHERE uid=:uid"),
                                       {"uid": runtime_uid}), 2)
            self.assertEqual(db.scalar(text("""
                SELECT count(*) FROM audit_events WHERE kind='runtime_integration_bind' AND outcome='succeeded'
                  AND ((operation_uid=:op1 AND target_uid=:v1) OR (operation_uid=:op2 AND target_uid=:v2))
            """), dict(op1=first.owner_operation_uid, v1=first.uid, op2=second.owner_operation_uid, v2=second.uid)), 2)


    def test_two_runtimes_of_one_agent_keep_distinct_exact_context_bindings(self):
        """Do not choose a first stored context or permit a duplicate current selection."""
        agent, first, _, _, _ = self.graph()
        key = ec.generate_private_key(ec.SECP256R1())
        name = _name("synthetic exact-context fixture")
        ca = _issue(key=key, issuer_key=key, subject=name, issuer=name, now=datetime.now(UTC), root=True)
        RuntimeOwnerHttp(self.client.app.state.database, ProtectedOwnerControlFile(self.control),
                         ca.public_bytes(serialization.Encoding.PEM)).configure(self.client.app)
        second, _ = self.mutate(f"/api/agents/{agent['uid']}/runtimes", {"name":"Second context"})
        selection = {"adapter_id":"codex", "adapter_version":"fixture", "protocol_profile_digest":"a"*64,
                     "configuration_fingerprint":"b"*64,"environment_uid":str(uuid4()),"context_id":"context-a"}
        route_a, route_b = (f"/api/runtimes/{runtime['uid']}/integration" for runtime in (first,second))
        self.new_session()
        bound_a, _ = self.mutate(route_a, {"expected_integration_uid":None,"selection":selection})
        self.mutate(route_b, {"expected_integration_uid":None,"selection":selection}, expected=409)
        bound_b, _ = self.mutate(route_b, {"expected_integration_uid":None,
                                         "selection":selection | {"context_id":"context-b"}})
        self.assertEqual(bound_a["agent_uid"], bound_b["agent_uid"])
        self.assertNotEqual(bound_a["uid"], bound_b["uid"])
        self.new_session()
        self.mutate(route_a, {"expected_integration_uid":bound_b["uid"],
                             "selection":selection | {"context_id":"context-c"}}, expected=409)
        self.assertEqual(self.inventory(route_a)["uid"],bound_a["uid"])
        self.assertEqual(self.inventory(route_b)["uid"],bound_b["uid"])

    def test_runtime_participation_requires_fresh_exact_owner_cas(self):
        _, runtime, _, _, _ = self.graph()
        uid = UUID(runtime["uid"])
        route = f"/api/runtimes/{uid}/participation-mode"
        now = datetime.now(UTC)
        key = ec.generate_private_key(ec.SECP256R1())
        name = _name("synthetic participation fixture")
        ca = _issue(key=key, issuer_key=key, subject=name, issuer=name, now=now, root=True)
        app = self.client.app
        RuntimeOwnerHttp(app.state.database, ProtectedOwnerControlFile(self.control),
                         ca.public_bytes(serialization.Encoding.PEM)).configure(app)
        self.assertEqual(self.client.get(route, headers=self.headers).json()["mode"], "normal")
        self.assertEqual(self.inventory(f"/api/runtimes/{uid}/presence")["connection"], "disconnected")
        self.assertEqual(self.inventory(f"/api/runtimes/{uid}/observations"), {"items":[], "before":None})
        self.assertEqual(self.inventory(f"/api/runtimes/{uid}/integration-history"), {"items":[], "before":None})
        selection = {"adapter_id":"codex","adapter_version":"fixture","protocol_profile_digest":"a"*64,
                     "configuration_fingerprint":"b"*64,"environment_uid":str(uuid4()),"context_id":"synthetic fixture"}
        bound, operation = self.mutate(f"/api/runtimes/{uid}/integration",
                                       {"expected_integration_uid":None,"selection":selection})
        self.assertEqual(self.inventory("/api/runtime-integration-operations/"+operation),bound)
        self.assertEqual(self.client.get("/api/runtime-integration-operations/"+str(uuid4()),
                                         headers=self.headers).status_code,404)
        self.assertEqual(self.client.post(route, json={"expected_version": 0, "mode": "draining"},
                                          headers=self.headers).status_code, 401)
        changed, op = self.mutate(route, {"expected_version": 0, "mode": "draining"})
        self.assertEqual((changed["mode"], changed["version"], changed["owner_operation_uid"]), ("draining", 1, op))
        self.mutate(route, {"expected_version": 0, "mode": "normal"}, expected=409)
        snapshot = self.client.get(route, headers=self.headers).json()
        self.assertEqual(snapshot["mode"], "draining")
        self.new_session()
        self.mutate(f"/api/runtimes/{uid}/integration", {"expected_integration_uid":bound["uid"],
            "selection":selection | {"context_id":"explicit replacement context", "environment_uid":str(uuid4())}})
        self.assertEqual(self.client.get(route, headers=self.headers).json(), snapshot)
        with self.runtime.open() as scope, scope.transactions.transaction():
            self.assertFalse(scope.runtime_participation.change(uid, uuid4(), b'{"expected_version":1,"mode":"normal"}'))
        with self.assertRaises(DBAPIError), self.runtime.engine.begin() as db:
            db.execute(text("UPDATE agent_runtimes SET participation_mode='normal' WHERE uid=:uid"), {"uid": uid})
        with self.connection() as db:
            self.assertTrue(db.scalar(text("SELECT EXISTS (SELECT 1 FROM audit_events WHERE operation_uid=:op "
                "AND kind='runtime_participation_change' AND outcome='succeeded')"), {"op": op}))

    def test_capability_publication_is_scope_bound_audited_and_compare_and_set(self):
        """Exercise the exact protected publication on disposable PostgreSQL."""
        from src.backend.domain.errors.runtime_presence import RuntimePresenceConflictError
        from src.backend.domain.runtime_capability_manifest import ManifestSubject
        from src.backend.services.models.runtime_capabilities import CapabilityDocumentInput, CapabilityPublicationInput
        from src.backend.services.runtime_capabilities import CapabilityManifestAdmin

        agent, runtime, _, _, _ = self.graph()
        uid = UUID(runtime["uid"])
        route = f"/api/runtimes/{uid}/capability-manifest"
        document = CapabilityDocumentInput(version=1, claims=[{
            "name":"heartbeat", "kind":"integration", "description":"Synthetic declaration",
            "source_kind":"owner", "implementation_source":"fixture.v1", "sample_uid":None,
        }])
        candidate = dict(expected_revision_uid=None, expected_high_water=0, document=document.model_dump(mode="json"),
                         document_digest=document.digest().hex())

        def publish(payload, target=uid):
            command = CapabilityPublicationInput.model_validate(payload)
            raw = json.dumps(payload, separators=(",", ":")).encode()
            with patch("src.backend.services.api.owner_api.is_fenced_write", lambda value: value == route):
                headers = self.approve(route, raw)
            operation = OwnerOperation.from_request(UUID(headers["X-Lighthouse-Operation"]), "POST", route, raw)
            with self.runtime.open() as scope:
                fence = self.client.app.state.owner_write_api.admit_write(
                    scope, self.bearer, operation, AuditEventKind.CAPABILITY_MANIFEST_PUBLISH, AuditTarget.CAPABILITY_REVISION,
                )
                return CapabilityManifestAdmin(scope.runtime_capabilities, scope.registry, scope.transactions).publish(
                    ManifestSubject.RUNTIME, target, raw, command, fence,
                )

        first = publish(candidate)
        self.assertEqual((first.ordinal, first.document_digest), (1, document.digest()))
        with self.assertRaises(RuntimePresenceConflictError):
            publish(candidate)
        with self.assertRaises(RuntimePresenceConflictError):
            publish(candidate, UUID(agent["uid"]))
        second = publish(candidate | {"expected_revision_uid":str(first.revision_uid), "expected_high_water":1})
        self.assertEqual((second.manifest_uid, second.ordinal), (first.manifest_uid, 2))
        self.assertNotEqual(first.revision_uid, second.revision_uid)
        with self.connection() as db:
            rows = db.execute(text("SELECT target_uid FROM audit_events WHERE kind='capability_manifest_publish' "
                                   "AND outcome='succeeded'")).scalars()
            self.assertEqual(set(rows), {first.revision_uid, second.revision_uid})
            binding = db.execute(text("SELECT agent_uid, runtime_uid, revision_uid FROM capability_manifests WHERE uid=:uid"),
                                 {"uid":first.manifest_uid}).one()
            self.assertEqual(tuple(binding),(UUID(agent["uid"]), uid, second.revision_uid))
        for statement in ("DELETE FROM capability_manifest_revisions", "UPDATE capability_manifests SET high_water=3",
                          "DELETE FROM capability_verifications"):
            with self.subTest(statement=statement), self.assertRaises(DBAPIError), self.runtime.engine.begin() as db:
                db.execute(text(statement))

    def test_capability_publication_native_owner_route_never_discovers_an_agent(self):
        """Use actual disposable HTTPS ASGI, the existing fresh gate and PostgreSQL."""
        from src.backend.services.models.runtime_capabilities import CapabilityDocumentInput

        agent, runtime, _, _, _ = self.graph()
        route = f"/api/agents/{agent['uid']}/capability-manifest"
        sibling = f"/api/runtimes/{runtime['uid']}/capability-manifest"
        document = CapabilityDocumentInput(version=1, claims=[])
        payload = dict(expected_revision_uid=None, expected_high_water=0, document=document.model_dump(mode="json"),
                       document_digest=document.digest().hex())
        body = json.dumps(payload, separators=(",", ":")).encode()
        self.assertEqual(self.client.post(route, json=payload, headers=self.headers).status_code, 401)
        headers = self.approve(route, body)
        self.assertEqual(self.client.post(sibling, content=body, headers=headers).status_code, 401)
        response = self.client.post(route, content=body, headers=headers)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(response.json()["document_digest"], document.digest().hex())
        self.assertEqual(response.json()["operation_uid"], headers["X-Lighthouse-Operation"])
        self.assertEqual(self.client.post(route, content=body, headers=headers).status_code, 409)
        receipt_route = "/api/capability-manifest-operations/" + headers["X-Lighthouse-Operation"]
        self.assertEqual(self.inventory(receipt_route), response.json())
        self.assertEqual(self.client.get(receipt_route + "?refresh=1", headers=self.headers).status_code, 422)
        self.assertEqual(self.client.get(receipt_route).status_code, 401)
        with self.connection() as db:
            self.assertIsNone(db.scalar(text("SELECT runtime_uid FROM capability_manifests WHERE agent_uid=:agent"),
                                               {"agent":UUID(agent["uid"])}))


    def test_capability_verification_preserves_history_and_refuses_old_pass_after_failure(self):
        """Accept/withdraw synthetic reports only through exact current Owner authority."""
        from src.backend.services.models.runtime_capabilities import CapabilityDocumentInput

        agent, _, _, _, _ = self.graph()
        route = f"/api/agents/{agent['uid']}/capability-manifest"
        doc = CapabilityDocumentInput(version=1, claims=[{
            "name":"heartbeat", "kind":"integration", "description":"Integration claim", "source_kind":"owner",
            "implementation_source":"fixture.v1", "sample_uid":None,
        }])
        published, _ = self.mutate(route, dict(expected_revision_uid=None, expected_high_water=0,
                                               document=doc.model_dump(mode="json"), document_digest=doc.digest().hex()))
        evidence = f"/api/capability-manifest-revisions/{published['revision_uid']}/verifications"
        tested = datetime.now(UTC) - timedelta(hours=25)
        report = dict(capability="heartbeat", claim_kind="integration", profile="manifest_structure_v1",
                      criterion="document_v1", criterion_version="v1", criterion_digest="a"*64, outcome="passed",
                      implementation_source="fixture.v1", reference="fixture-result:one", evidence_digest="b"*64,
                      digest_source="measured", evidence_run_uid=str(uuid4()), producer="Fixture",
                      verifier="Controller", tested_at=tested.isoformat(), factors={})
        first, _ = self.mutate(evidence, {"expected_verification_uid":None, "report":report})
        self.assertEqual(first["outcome"], "passed")
        self.assertEqual(self.inventory(evidence)["items"][0]["applicability"], "applicable")
        self.new_session()
        failed_report = report | {"outcome":"failed", "tested_at":(tested+timedelta(seconds=5)).isoformat(),
                                  "evidence_run_uid":str(uuid4())}
        failed, _ = self.mutate(evidence, {"expected_verification_uid":first["uid"], "report":failed_report})
        head = self.inventory(evidence)["items"][0]
        self.assertEqual((head["uid"], head["applicability"]), (failed["uid"], "failed"))
        self.mutate(evidence, {"expected_verification_uid":failed["uid"], "report":report}, expected=409)
        self.new_session()
        changed, op = self.mutate(evidence+"/withdrawal", {"expected_verification_uid":failed["uid"], "reason":"fixture withdrawal"})
        self.assertEqual((changed["previous_uid"],changed["record_kind"],changed["outcome"]),
                         (failed["uid"],"acceptance_withdrawal",None))
        self.assertEqual(self.inventory("/api/capability-verification-operations/"+op), changed)
        items = self.inventory(evidence)["items"]
        self.assertEqual([item["applicability"] for item in items], ["withdrawn","historical","historical"])
        self.assertEqual(len(self.inventory(evidence+"?before="+changed["uid"])["items"]), 2)
        self.assertTrue(self.inventory(route)["confirmed"])
        with self.runtime.open() as scope, scope.transactions.transaction(read_only=True):
            capture = scope.runtime_trust.pass4_capture(remaining=32)
            self.assertEqual(len(capture.modes),1)
            self.assertEqual(str(capture.manifest_heads[0].revision_uid),published["revision_uid"])
            self.assertEqual(str(capture.verification_heads[0].uid),changed["uid"])
            self.assertEqual(len(capture.verification_heads[0].result_digest),64)
        self.assertEqual(self.inventory(f"/api/capability-manifests/{published['manifest_uid']}/revisions")["items"][0]["uid"],
                         published["revision_uid"])
        self.mutate(evidence+"/withdrawal", {"expected_verification_uid":failed["uid"], "reason":"stale"}, expected=409)
        with self.connection() as db:
            rows = tuple(db.execute(text("SELECT outcome, tested_at, report->>'producer', report->>'verifier', owner_uid "
                                         "FROM capability_verifications ORDER BY recorded_at")).all())
            self.assertEqual(tuple(row[0] for row in rows), ("passed","failed",None))
            self.assertEqual(tuple(rows[0][2:]), ("Fixture","Controller",self.owner_uid))
            self.assertIsNone(rows[-1][1])
            self.assertEqual(db.scalar(text("SELECT count(*) FROM audit_events WHERE outcome='succeeded' "
                                            "AND kind IN ('capability_verification_accept','capability_verification_withdraw')")), 3)

    def test_competing_capability_publications_have_one_winner_and_retain_history(self):
        """Race two independently approved exact-head writes through the real API."""
        from src.backend.services.models.runtime_capabilities import CapabilityDocumentInput

        agent, _, _, _, _ = self.graph()
        route = f"/api/agents/{agent['uid']}/capability-manifest"
        document = CapabilityDocumentInput(version=1, claims=[])
        raw = json.dumps(dict(expected_revision_uid=None, expected_high_water=0,
                             document=document.model_dump(mode="json"),
                             document_digest=document.digest().hex()), separators=(",", ":")).encode()
        approvals = [self.approve(route, raw), self.approve(route, raw)]
        barrier = Barrier(2)

        def publish(headers):
            barrier.wait(timeout=5)
            return self.client.post(route, headers=headers, content=raw)

        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(publish, approvals))
        self.assertEqual(sorted(reply.status_code for reply in replies), [200, 409])
        winner = next(reply.json() for reply in replies if reply.status_code == 200)
        current = self.inventory(route)
        self.assertEqual(current["revision_uid"], winner["revision_uid"])
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT count(*) FROM capability_manifests")), 1)
            self.assertEqual(db.scalar(text("SELECT count(*) FROM capability_manifest_revisions")), 1)
            self.assertEqual(db.scalar(text("SELECT high_water FROM capability_manifests")), 1)
            self.assertEqual(db.scalar(text("SELECT count(*) FROM audit_events WHERE "
                                           "kind='capability_manifest_publish' AND outcome='succeeded'")), 1)

    def test_nonpasses_and_different_criteria_never_restore_an_older_green_result(self):
        """Use actual append-only evidence heads, not just profile projection fakes."""
        from src.backend.services.models.runtime_capabilities import CapabilityDocumentInput

        agent, _, _, _, _ = self.graph()
        route = f"/api/agents/{agent['uid']}/capability-manifest"
        document = CapabilityDocumentInput(version=1, claims=[{
            "name":"heartbeat", "kind":"integration", "description":"Synthetic criterion test",
            "source_kind":"owner", "implementation_source":"fixture.v1", "sample_uid":None,
        }])
        published, _ = self.mutate(route, dict(expected_revision_uid=None, expected_high_water=0,
            document=document.model_dump(mode="json"), document_digest=document.digest().hex()))
        evidence = f"/api/capability-manifest-revisions/{published['revision_uid']}/verifications"
        tested = datetime.now(UTC)-timedelta(minutes=1)
        report = dict(capability="heartbeat", claim_kind="integration", profile="manifest_structure_v1",
            criterion="criterion_a", criterion_version="v1", criterion_digest="a"*64, outcome="passed",
            implementation_source="fixture.v1", reference="fixture:criterion-a", evidence_digest="b"*64,
            digest_source="measured", evidence_run_uid=str(uuid4()), producer="Fixture", verifier="Controller",
            tested_at=tested.isoformat(), factors={})
        first, _ = self.mutate(evidence, {"expected_verification_uid":None, "report":report})
        expected = first["uid"]
        for index, outcome in enumerate(("failed", "unsupported", "inconclusive"), 1):
            self.new_session()
            changed, _ = self.mutate(evidence, {"expected_verification_uid":expected,
                "report": report | {"outcome":outcome, "evidence_run_uid":str(uuid4()),
                                    "tested_at":(tested+timedelta(seconds=index)).isoformat()}})
            expected = changed["uid"]
            self.assertEqual(self.inventory(evidence)["items"][0]["applicability"], outcome)
        self.new_session()
        other, _ = self.mutate(evidence, {"expected_verification_uid":None,
            "report":report | {"criterion":"criterion_b", "criterion_digest":"c"*64,
                               "evidence_run_uid":str(uuid4())}})
        heads = {item["report"]["criterion"]:item for item in self.inventory(evidence)["items"]
                 if item["applicability"] != "historical"}
        self.assertEqual((heads["criterion_a"]["uid"], heads["criterion_a"]["applicability"]),
                         (expected,"inconclusive"))
        self.assertEqual((heads["criterion_b"]["uid"], heads["criterion_b"]["applicability"]),
                         (other["uid"],"applicable"))
        self.new_session()
        self.mutate(evidence, {"expected_verification_uid":expected, "report":report}, expected=409)
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT count(*) FROM capability_verifications")), 5)

    def test_runtime_owner_native_action_retains_exact_signature_and_one_time_result(self):
        _, runtime, machine, _, association = self.graph()
        control = ProtectedOwnerControlFile(self.control)
        now = datetime.now(UTC)
        key = ec.generate_private_key(ec.SECP256R1())
        name = _name("Owner fixture CA")
        ca = _issue(key=key,issuer_key=key,subject=name,issuer=name,now=now,root=True)
        client = _issue(key=ec.generate_private_key(ec.SECP256R1()),issuer_key=key,
                        subject=_name("Owner fixture leaf"),issuer=name,now=now)
        app = self.client.app
        RuntimeOwnerHttp(app.state.database,control,ca.public_bytes(serialization.Encoding.PEM)).configure(app)
        register = f"/api/machines/{machine['uid']}/certificates"
        certificate, _ = self.mutate(register, {"certificate_chain":client.public_bytes(serialization.Encoding.PEM).decode()})
        self.assertEqual(certificate["state"], "registered")
        runtime_app = create_runtime_app(app.state.database,control,"https://runtime.fixture.invalid")
        with TestClient(runtime_app,base_url="https://127.0.0.1") as remote:
            observed = remote.post("/runtime/v1/challenges",
                headers={"Lighthouse-Machine-Certificate":client.fingerprint(hashes.SHA256()).hex()},
                json={"purpose":"certificate_probe","machine_certificate_uid":certificate["uid"]})
            self.assertEqual(observed.status_code,200,observed.text)
        self.new_session()
        active, _ = self.mutate(f"/api/machine-certificates/{certificate['uid']}/activate",{})
        self.assertEqual(active["state"], "active")
        path = f"/api/runtimes/{runtime['uid']}/enrollment-authorizations"
        fields = dict(runtime_uid=runtime["uid"],machine_uid=machine["uid"],
                      machine_certificate_uid=certificate["uid"],association_uid=association["uid"])
        body = json.dumps(fields,separators=(",",":")).encode()
        headers = self.approve(path,body)
        self.assertEqual(self.client.post(path,content=body+b" ",headers=headers).status_code,401)
        self.assertEqual(self.client.post(path,content=body,
            headers={k:v for k,v in headers.items() if k.lower()!="x-lighthouse-csrf"}).status_code,403)
        result = self.client.post(path,content=body,headers=headers)
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(result.headers["cache-control"],"no-store")
        credential = result.json()["credential"]
        self.assertEqual(self.client.post(path,content=body,headers=headers).status_code,409)
        self.assertNotIn("credential", self.client.get(path,headers=self.headers).text.casefold())
        with self.connection() as db:
            record = db.execute(text("SELECT verifier,consumed_at FROM enrollment_authorizations")).one()
            self.assertEqual(record.verifier,sha256(decode_256(credential)).digest())
            self.assertIsNone(record.consumed_at)
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_authentication_keys")),0)
        read = f"/api/runtimes/{runtime['uid']}/authentication"
        self.assertEqual(self.client.get(read).status_code,401)
        self.assertEqual(self.client.get(read+"?ignored=1",headers=self.headers).status_code,422)
        metadata = self.client.get(read,headers=self.headers)
        self.assertEqual(metadata.status_code,200,metadata.text)
        self.assertNotIn(credential,metadata.text)
        self.assertNotIn("verifier",metadata.text.casefold())
        self.assertEqual(metadata.json()["authorizations"][0]["uid"],result.json()["uid"])
        self.assertEqual(metadata.json()["sessions"],[])
        listed = self.client.get(register,headers=self.headers)
        self.assertEqual(listed.status_code,200,listed.text)
        self.assertEqual(listed.json()[0]["serial"],certificate["serial"])
        leaf_path = f"/api/machine-certificates/{certificate['uid']}"
        self.new_session()
        self.mutate(leaf_path+"/revoke",{})
        view = self.client.get(leaf_path,headers=self.headers).json()
        self.assertEqual(view["state"],"revoked")
        self.assertIsNone(view["network_revocation_observed_at"])
        with self.connection() as db:
            observed_at = db.scalar(text("SELECT clock_timestamp()")).isoformat()
        self.new_session()
        self.mutate(leaf_path+"/revocation-confirmations",{
            "fingerprint":certificate["fingerprint"],"observed_at":observed_at,
            "result":"fresh_tls_connection_rejected",
        })
        self.assertIsNotNone(self.client.get(leaf_path,headers=self.headers).json()["network_revocation_observed_at"])

    def test_lifecycle_and_reassignment_preserve_history_and_audit_cascade(self):
        agent, runtime, machine, history, original = self.graph()
        agent_path, runtime_path, machine_path = (f"/api/{group}/{record['uid']}" for group, record in
                                                   (("agents", agent), ("runtimes", runtime), ("machines", machine)))
        self.assertEqual(runtime["status"], "pending_enrollment")
        self.assertTrue(machine['registered_at'])
        self.assertIsNone(machine['retired_at'])
        initial, = self.inventory(machine_path + '/machine-associations')
        self.assertEqual(initial, {'runtime': runtime, 'association': original})
        suspended, _ = self.mutate(machine_path + "/suspend", {})
        self.assertEqual(suspended['registered_at'], machine['registered_at'])
        self.assertIsNone(suspended['retired_at'])
        self.assertEqual(self.inventory(history), [original])
        self.mutate(runtime_path + "/suspend", {})
        self.assertEqual(self.inventory(history), [original])
        self.mutate(agent_path + "/retire", {})
        self.mutate(runtime_path + "/reactivate", {}, 409)
        self.new_session()
        self.mutate(agent_path + "/reactivate", {})
        self.assertEqual(self.inventory(runtime_path)["status"], "suspended")
        self.assertEqual(self.mutate(runtime_path + "/reactivate", {})[0]["status"], "pending_enrollment")
        target, _ = self.mutate("/api/machines", {"name": "Other host"})
        self.mutate(history, {"machine_uid": target["uid"]}, 409)
        replacement, change = self.mutate(history, {"machine_uid": target["uid"], "expected_uid": original["uid"]})
        self.assertNotEqual(original["uid"], replacement["uid"])
        self.mutate(history + "/close", {"expected_uid": original["uid"]}, 409)
        retired_machine, retired = self.mutate(f"/api/machines/{target['uid']}/retire", {})
        self.assertEqual(retired_machine['registered_at'], target['registered_at'])
        self.assertGreaterEqual(retired_machine['retired_at'], target['registered_at'])
        rows = self.inventory(history)
        self.assertEqual([row["close_reason"] for row in rows], ["machine_retired", "reassigned"])
        self.assertEqual(rows[0]["ended_at"], retired_machine["retired_at"])
        [closed_on_old] = self.inventory(machine_path + "/machine-associations")
        self.assertEqual(closed_on_old["association"]["close_reason"], "reassigned")
        self.assertEqual(self.inventory(runtime_path)["status"], "pending_enrollment")
        with self.connection() as db:
            for uid, expected in ((change, ["association_close", "association_reassign"]),
                                  (retired, ["association_close", "machine_retire"])):
                self.assertEqual(db.scalars(text("""
                    SELECT kind FROM audit_events WHERE operation_uid=:uid AND outcome='succeeded'
                    ORDER BY kind
                """), {"uid": uid}).all(), expected)
                self.assertEqual(db.scalar(text("SELECT count(*) FROM owner_grants WHERE operation_uid=:uid"),
                                           {"uid": uid}), 1)

    def test_atomic_cascade_rolls_back_if_child_or_terminal_audit_fails(self):
        agent, runtime, machine, history, original = self.graph()
        with self.connection() as db:
            db.execute(text("""
                CREATE FUNCTION block_fixture_audit() RETURNS trigger LANGUAGE plpgsql AS $$
                BEGIN
                    IF NEW.kind IN ('machine_retire','association_reassign','agent_suspend')
                       AND NEW.outcome='succeeded' THEN RAISE EXCEPTION 'fixture rejection'; END IF;
                    RETURN NEW;
                END $$;
            """))
            db.execute(text("CREATE TRIGGER fixture_audit BEFORE INSERT ON audit_events "
                            "FOR EACH ROW EXECUTE FUNCTION block_fixture_audit()"))
        self.mutate(f"/api/machines/{machine['uid']}/retire", {}, 503)
        self.mutate(f"/api/agents/{agent['uid']}/suspend", {}, 503)
        other, _ = self.mutate("/api/machines", {"name": "New"})
        self.mutate(history, {"machine_uid": other["uid"], "expected_uid": original["uid"]}, 503)
        self.assertEqual(self.inventory(history), [original])
        self.assertEqual(self.inventory(f"/api/machines/{machine['uid']}")["status"], "active")
        self.assertEqual(self.inventory(f"/api/runtimes/{runtime['uid']}")["status"], "pending_enrollment")
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT count(*) FROM audit_events WHERE kind='association_close'")), 0)

    def test_invalid_service_output_rolls_back_mutation_child_audit_and_never_replays(self):
        _, _, machine, history, original = self.graph()
        # A native row can exist without meeting the validated service representation.
        with self.connection() as db:
            db.execute(text("UPDATE machines SET name=' Invalid ' WHERE uid=:uid"), {"uid": machine["uid"]})
        path, body = f"/api/machines/{machine['uid']}/retire", b"{}"
        headers = self.approve(path, body)
        response = self.client.post(path, content=body, headers=headers)
        self.assertEqual(response.status_code, 503, response.text)
        self.assertEqual(response.json(), {"code": "registry_storage_unconfirmed"})
        self.assertEqual(self.inventory(history), [original])
        with self.connection() as db:
            state = db.execute(text("SELECT status, retired_at FROM machines WHERE uid=:uid"),
                               {"uid": machine["uid"]}).one()
            self.assertEqual(tuple(state), ("active", None))
            audit = db.execute(text("""
                SELECT kind, outcome FROM audit_events WHERE operation_uid=:uid ORDER BY kind
            """), {"uid": headers["X-Lighthouse-Operation"]}).all()
            self.assertEqual([tuple(row) for row in audit],
                             [("grant_consumed", "admitted"), ("machine_retire", "failed")])
            db.execute(text("UPDATE machines SET name='Repaired fixture' WHERE uid=:uid"), {"uid": machine["uid"]})
        replay = self.client.post(path, content=body, headers=headers)
        self.assertEqual(replay.status_code, 409, replay.text)
        self.assertEqual(self.inventory(history), [original])

    def test_machine_can_host_multiple_runtimes_and_retirement_is_historical(self):
        agent, runtime, machine, path, original = self.graph()
        other, _ = self.mutate(f"/api/agents/{agent['uid']}/runtimes", {"name": "Second"})
        other_path = f"/api/runtimes/{other['uid']}/machine-associations"
        self.mutate(other_path, {"machine_uid": machine["uid"]})
        machine_path = f"/api/machines/{machine['uid']}/machine-associations"
        before = self.inventory(machine_path)
        self.assertEqual({item["runtime"]["uid"] for item in before}, {runtime["uid"], other["uid"]})
        self.mutate(f"/api/runtimes/{runtime['uid']}/retire", {})
        self.assertEqual(self.inventory(path)[0]["close_reason"], "runtime_retired")
        self.assertEqual(self.inventory(path)[0]["uid"], original["uid"])
        self.assertIsNone(self.inventory(other_path)[0]["ended_at"])
        self.assertEqual(self.inventory(f"/api/runtimes/{runtime['uid']}")["status"], "retired")
        self.assertEqual(len(self.inventory(machine_path)), 2)

    def test_real_role_denials_and_native_constraints(self):
        agent, runtime, machine, history, original = self.graph()
        statements = (
            ("DELETE FROM agents", "42501"), ("TRUNCATE machines", "42501"),
            ("ALTER TABLE agent_runtimes ADD COLUMN blocked text", "42501"),
            ("UPDATE agent_runtimes SET agent_uid = agent_uid", "42501"),
            ("UPDATE agents SET status = 'online'", "23514"),
            ("UPDATE machines SET status = 'retired'", "23514"),
            ("UPDATE machines SET registered_at = registered_at", "42501"),
            ("INSERT INTO agent_runtimes VALUES (gen_random_uuid(),'x','','active',gen_random_uuid())", "23503"),
            ("INSERT INTO runtime_machine_associations "
             "SELECT gen_random_uuid(),runtime_uid,machine_uid,started_at,NULL,NULL "
             "FROM runtime_machine_associations", "23505"),
        )
        for sql, state in statements:
            with self.subTest(sql=sql), self.assertRaises(DBAPIError) as failed:
                with self.runtime.engine.begin() as db:
                    db.execute(text(sql))
            self.assertEqual(failed.exception.orig.sqlstate, state)
        self.mutate(history + "/close", {"expected_uid": original["uid"]})
        with self.assertRaises(DBAPIError) as failed, self.runtime.engine.begin() as db:
            db.execute(text("UPDATE runtime_machine_associations SET ended_at=NULL,close_reason=NULL"))
        self.assertEqual(failed.exception.orig.sqlstate, "23514")

    def concurrent(self, *requests):
        """Approve first, then submit simultaneously without sharing worker state."""
        prepared = []
        for path, value in requests:
            body = json.dumps(value, separators=(",", ":")).encode()
            prepared.append((path, body, self.approve(path, body)))
        gate = Barrier(len(prepared))

        def submit(record):
            path, body, headers = record
            client = TestClient(self.client.app, base_url="https://127.0.0.1")
            try:
                gate.wait(5)
                return client.post(path, content=body, headers=headers).status_code
            finally:
                client.close()

        with ThreadPoolExecutor(max_workers=len(prepared)) as workers:
            return sorted(workers.map(submit, prepared, timeout=10))

    def test_competing_registration_and_agent_retirement(self):
        agent, _ = self.mutate("/api/agents", {"name": "Agent"})
        base = f"/api/agents/{agent['uid']}"
        outcomes = self.concurrent((base + "/runtimes", {"name": "Competing"}),
                                   (base + "/retire", {}))
        self.assertIn(outcomes, ([200, 200], [200, 409]))
        self.assertEqual(self.inventory(base)["status"], "retired")
        rows = self.inventory(base + "/runtimes")
        self.assertEqual([row["status"] for row in rows], ["suspended"] if outcomes == [200, 200] else [])

    def test_competing_associate_reassign_and_machine_retirement(self):
        agent, _ = self.mutate("/api/agents", {"name": "Agent"})
        runtime, _ = self.mutate(f"/api/agents/{agent['uid']}/runtimes", {"name": "Runtime"})
        machine, _ = self.mutate("/api/machines", {"name": "Machine"})
        other, _ = self.mutate("/api/machines", {"name": "Other"})
        path = f"/api/runtimes/{runtime['uid']}/machine-associations"
        self.assertEqual(self.concurrent((path, {"machine_uid": machine["uid"]}),
                                         (path, {"machine_uid": other["uid"]})), [200, 409])
        previous, = self.inventory(path)
        destination = other if previous["machine_uid"] == machine["uid"] else machine
        outcomes = self.concurrent(
            (path, {"machine_uid": destination["uid"], "expected_uid": previous["uid"]}),
            (f"/api/machines/{destination['uid']}/retire", {}),
        )
        self.assertIn(outcomes, ([200, 200], [200, 409]))
        rows = self.inventory(path)
        if outcomes == [200, 200]:
            self.assertEqual([item["close_reason"] for item in rows], ["machine_retired", "reassigned"])
        else:
            self.assertEqual(rows, [previous])

    def test_competing_registrations_do_not_invent_name_identity(self):
        for group in ("agents", "machines"):
            path = "/api/" + group
            request = (path, {"name": "Same display name"})
            self.assertEqual(self.concurrent(request, request), [200, 200])
            self.assertEqual(len({row["uid"] for row in self.inventory(path)}), 2)
        agent = self.inventory("/api/agents")[0]
        path = f"/api/agents/{agent['uid']}/runtimes"
        request = (path, {"name": "Same Runtime label"})
        self.assertEqual(self.concurrent(request, request), [200, 200])
        self.assertEqual(len({row["uid"] for row in self.inventory(path)}), 2)

    def test_competing_reassignments_preserve_one_open_interval(self):
        _, _, _, path, current = self.graph()
        targets = [self.mutate("/api/machines", {"name": label})[0] for label in ("Next", "Other")]
        writes = ((path, {"machine_uid": target["uid"], "expected_uid": current["uid"]}) for target in targets)
        self.assertEqual(self.concurrent(*writes), [200, 409])
        opened, closed = self.inventory(path)
        self.assertIsNone(opened["ended_at"])
        self.assertEqual((closed["uid"], closed["close_reason"]), (current["uid"], "reassigned"))

    def test_insert_failure_restores_open_interval(self):
        _, _, _, path, original = self.graph()
        other, _ = self.mutate("/api/machines", {"name": "Destination"})
        with self.connection() as db:
            db.execute(text("""
                CREATE FUNCTION block_association_insert() RETURNS trigger LANGUAGE plpgsql AS $$
                BEGIN RAISE EXCEPTION 'fixture rejection'; END $$;
            """))
            db.execute(text("CREATE TRIGGER fixture_insert BEFORE INSERT ON runtime_machine_associations "
                            "FOR EACH ROW EXECUTE FUNCTION block_association_insert()"))
        self.mutate(path, {"machine_uid": other["uid"], "expected_uid": original["uid"]}, 503)
        self.assertEqual(self.inventory(path), [original])

    def test_revocation_after_claim_prevents_registry_write(self):
        """Introduce a separate committed revocation between admission and final scope."""
        path, body = "/api/agents", b'{"name":"Not saved"}'
        headers = self.approve(path, body)
        api = self.client.app.state.owner_write_api
        original_admit = api.admit_write

        def revoking(*args):
            fence = original_admit(*args)
            with self.runtime.open() as worker, worker.transactions.transaction():
                worker.owner_sessions.revoke(self.session.uid, worker.owner_sessions.now())
            return fence

        api.admit_write = revoking
        self.assertEqual(self.client.post(path, headers=headers, content=body).status_code, 401)
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT count(*) FROM agents")), 0)
            self.assertEqual(db.scalar(text("SELECT outcome FROM owner_grants WHERE operation_uid=:uid"),
                                       {"uid": headers["X-Lighthouse-Operation"]}), "failed")

    def test_owner_grant_expiring_while_waiting_for_registry_is_rejected(self):
        """Observe a real waiting writer; do not substitute unmeasured sleep for ordering."""
        path, body = "/api/agents", b'{"name":"Timed out"}'
        headers = self.approve(path, body)
        params = {"uid": headers["X-Lighthouse-Operation"]}
        with self.connection() as db:
            db.execute(text("""
                UPDATE owner_grants SET expires_at=clock_timestamp()+interval '3 seconds'
                WHERE operation_uid=:uid
            """), params)
        with ThreadPoolExecutor(max_workers=1) as executor:
            with self.connection() as blocker:
                blocker.execute(text("SELECT pg_catalog.pg_advisory_xact_lock(1279870792, 2)"))
                call = executor.submit(self.client.post, path, content=body, headers=headers)
                deadline = monotonic() + 2
                while not blocker.scalar(text("""
                    SELECT EXISTS (SELECT 1 FROM pg_locks
                        WHERE locktype='advisory' AND classid=1279870792 AND objid=2
                        AND NOT granted AND database=(SELECT oid FROM pg_database WHERE datname=current_database()))
                """)):
                    self.assertLess(monotonic(), deadline, "Writer did not reach the Registry lock")
                    sleep(.025)
                blocker.execute(text("""
                    SELECT pg_sleep(GREATEST(0,EXTRACT(EPOCH FROM expires_at-clock_timestamp()))+0.05)
                    FROM owner_grants WHERE operation_uid=:uid
                """), params)
            reply = call.result(timeout=5)
        self.assertEqual(reply.status_code, 409, reply.text)
        self.assertEqual(reply.json(), {"code": "owner_operation_held"})
        self.assertEqual(self.inventory(path), [])
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT outcome FROM owner_grants WHERE operation_uid=:uid"),
                                       params), "failed")

    def test_registry_lock_serializes_separate_runtime_connections(self):
        with self.runtime.open() as scope, scope.transactions.transaction():
            scope.registry.serialize()
            with self.assertRaises(DBAPIError) as held, self.runtime.engine.begin() as contender:
                contender.execute(text("SET LOCAL lock_timeout='100ms'"))
                contender.execute(text("SELECT pg_catalog.pg_advisory_xact_lock(1279870792, 2)"))
            self.assertEqual(held.exception.orig.sqlstate, "55P03")
        with self.runtime.open() as scope, scope.transactions.transaction():
            scope.registry.serialize()


class RegistryUpgradeTests(PostgresTestCase):
    def test_baseline_recovery_upgrade_retains_full_issuance_window(self):
        with self.connection() as db:
            config = Config(str(ROOT / "alembic.ini"))
            config.attributes["connection"] = db
            command.downgrade(config, "20261203_16")
            uid = uuid4()
            db.execute(text("INSERT INTO runtime_presence_admission VALUES "
                            "(:uid, NULL, array_fill(clock_timestamp(), ARRAY[600]))"), {"uid": uid})
            query = text("SELECT accepted FROM runtime_presence_admission WHERE uid=:uid")
            original = db.scalar(query, {"uid": uid})
            self.assertEqual(len(original), 600)
            command.upgrade(config, "head")
            self.assertEqual(db.scalar(query, {"uid": uid}), original)
        # Reopen from another database transaction; the migration did not depend on process memory.
        with self.connection() as db:
            self.assertEqual(db.scalar(query, {"uid": uid}), original)
            config = Config(str(ROOT / "alembic.ini"))
            config.attributes["connection"] = db
            command.downgrade(config, "20261203_17")
            self.assertEqual(db.scalar(query, {"uid": uid}), original)
            command.upgrade(config, "head")
            self.assertEqual(db.scalar(query, {"uid": uid}), original)
            db.execute(text("UPDATE runtime_presence_admission "
                            "SET accepted=accepted || array_fill(clock_timestamp(),ARRAY[150]) WHERE uid=:uid"),
                       {"uid":uid})
            self.assertEqual(len(db.scalar(query, {"uid":uid})), 750)
        with self.assertRaises(DBAPIError), self.connection() as db:
            db.execute(text("UPDATE runtime_presence_admission SET accepted=accepted || clock_timestamp() "
                            "WHERE uid=:uid"), {"uid": uid})

    def test_populated_pass_one_rows_survive_upgrade(self):
        def signature(connection):
            names = ("repo_accounts", "projects", "repo_account_authorizations", "owners",
                     "installation_security", "owner_authenticators")
            return tuple(connection.scalars(text(f"SELECT row_to_json(t)::text FROM public.{name} t")).all()
                         for name in names)

        with self.connection() as db:
            config = Config(str(ROOT / "alembic.ini"))
            config.attributes["connection"] = db
            command.downgrade(config, "20261202_07")
            params = {"a": uuid4(), "p": uuid4(), "o": uuid4(), "i": uuid4(), "c": uuid4()}
            db.execute(text("INSERT INTO repo_accounts VALUES (:a,70,'fixture','user','label')"), params)
            db.execute(text("""
                INSERT INTO projects (uid, repo_account_uid, github_repository_id, github_repository, name, description)
                VALUES (:p,:a,80,'fixture/local','Project','description')
            """), params)
            db.execute(text("""
                INSERT INTO repo_account_authorizations
                    (uid,repo_account_uid,github_user_id,github_app_id,installation_id,client_id,
                     credential_key,authorized_at,refresh_state)
                VALUES (gen_random_uuid(),:a,81,82,83,'fixture','disposable-ref',100,'ready')
            """), params)
            db.execute(text("INSERT INTO owners (uid) VALUES (:o)"), params)
            db.execute(text("INSERT INTO installation_security (uid,owner_uid,authority_epoch,mode)"
                            " VALUES (:i,:o,1,'ready')"), params)
            db.execute(text("INSERT INTO owner_authenticators (uid,owner_uid,credential_id,public_key,sign_count)"
                            " VALUES (:c,:o,decode('0102','hex'),decode('0304','hex'),1)"), params)
            before = signature(db)
            command.upgrade(config, "head")
            self.assertEqual(signature(db), before)
            self.assertEqual(db.scalar(text("SELECT version_num FROM alembic_version")), "20261203_19")
            self.assertEqual(db.scalar(text("SELECT count(*) FROM agents")), 0)
