"""Prove the Owner recovery fence against a real historical PostgreSQL backup."""

import base64
import json
import os
import shutil
import subprocess
import unittest
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import make_url

from src.backend.infrastructure.adapters.owner_control import ProtectedOwnerControlFile
from src.backend.services.api.owner_api import configure_owner_api
from src.backend.services.api.project_api import create_app
from src.backend.services.api.runtime_app import create_runtime_app
from src.backend.services.api.runtime_owner_api import RuntimeOwnerHttp
from src.backend.services.owner_session_authority import digest_owner_bearer
from tests.postgres_fixtures import PostgresTestCase
from tests import test_owner_webauthn as synthetic
from tests.runtime_recovery_fixture import ORIGIN, OwnerWrites, RuntimeCredential, authority_snapshot, disposable_ca
from tests.runtime_wire.exercise import ENROLL
from tests.runtime_wire.pki import pem


def encoded(raw):
    """Render the canonical synthetic protocol field."""
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def measurement(identity):
    """Render the same measured database tuple required by the control parser."""
    return {"system_identifier": identity.system_identifier, "database_oid": identity.database_oid}


@unittest.skipUnless(
    os.environ.get("LIGHTHOUSE_TEST_OWNER_RUNTIME") == "1"
    and all(shutil.which(name) for name in ("pg_dump", "pg_restore")),
    "requires the explicitly disposable runtime-role cluster and PostgreSQL client tools",
)
class OwnerRestorePostgresTests(PostgresTestCase):
    """Run the real API/SQL boundary across a physical replacement of the app object."""

    def admin_client(self, tool, database, *args):
        """Run a PostgreSQL backup utility only against a fixture-owned database."""
        self.assertTrue(database.startswith("lighthouse_test_"))
        self.assertEqual(len(database), 48)
        url = self._admin_url
        env = {key: value for key, value in os.environ.items() if not key.startswith("PG")}
        env.update(PGHOST=url.host, PGPORT=str(url.port or 5432), PGUSER=url.username,
                   PGPASSWORD=url.password, PGDATABASE=database, PGCONNECT_TIMEOUT="5")
        result = subprocess.run((tool, "--no-password", *args), check=False, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        self.assertEqual(result.returncode, 0, f"{tool} failed in the disposable fixture")

    def clients(self, database, path, ca):
        """Use the actual Owner middleware and a new runtime connection pool."""
        url = make_url(self.url).set(database=database, username="lighthouse_runtime")
        app = create_app(url.render_as_string(hide_password=False))
        database = app.state.database
        self.addCleanup(database.dispose)
        control = ProtectedOwnerControlFile(path)
        configure_owner_api(app, path)
        RuntimeOwnerHttp(database, control, pem(ca)).configure(app)
        runtime = create_runtime_app(database, control, ORIGIN)
        owner_client = TestClient(app, base_url="https://127.0.0.1")
        runtime_client = TestClient(runtime, base_url="https://127.0.0.1")
        return database, owner_client, runtime_client

    def denied(self, db, client, old, pending, permit, status, *, epoch=None):
        before = authority_snapshot(db)
        old.assert_denied(client, status, epoch=epoch)
        permits = (permit,) if epoch is None else (permit, permit | {"authority_epoch": epoch})
        for submission in permits:
            reply = pending.send(client, ENROLL, submission)
            self.assert_status(reply, status)
            self.assertEqual(reply.json(), {
                "code": "runtime_recovery_required" if status == 503 else "runtime_proof_rejected",
            })
        self.assertEqual(authority_snapshot(db), before)

    def assert_status(self, response, expected):
        """Avoid including a token-bearing response body in failure output."""
        self.assertEqual(response.status_code, expected)

    def test_restored_backup_cannot_revive_old_authority(self):
        self.exercise_recovery(restore=True)

    def test_exceptional_recovery_without_restore_retires_populated_runtime_trust(self):
        self.exercise_recovery(restore=False)

    def exercise_recovery(self, *, restore):
        target_name = self.database_name
        if restore:
            target_name = "lighthouse_test_" + uuid4().hex
            with self._admin.connect() as connection:
                connection.exec_driver_sql(f'CREATE DATABASE "{target_name}"')

            def remove_target():
                with self._admin.connect() as connection:
                    connection.exec_driver_sql(f'DROP DATABASE "{target_name}" WITH (FORCE)')

            self.addCleanup(remove_target)
        with TemporaryDirectory(prefix="lighthouse-restore-test-") as temporary:
            folder = Path(temporary)
            control = folder / "control.json"
            ca = disposable_ca()
            source_pool, original, original_runtime = self.clients(self.database_name, control, ca[1])
            old = synthetic.OwnerWebAuthnTests()
            old.setUp()
            owner, installation, paper = old.uid, uuid4(), uuid4()
            old_credential = old.register()
            registry_agent, registry_machine, registry_runtime, registry_history = [uuid4() for _ in range(4)]
            permit_runtime, permit_history = uuid4(), uuid4()
            with self.connection() as connection:
                connection.execute(text("INSERT INTO owners (uid) VALUES (:uid)"), {"uid": owner})
                connection.execute(text("""
                    INSERT INTO installation_security (uid, owner_uid, authority_epoch, mode)
                    VALUES (:installation, :owner, 1, 'ready')
                """), {"installation": installation, "owner": owner})
                connection.execute(text("""
                    INSERT INTO owner_authenticators (uid, owner_uid, credential_id, public_key, sign_count)
                    VALUES (:uid, :owner, :credential, :key, 0)
                """), {"uid": uuid4(), "owner": owner, "credential": old.id, "key": old_credential.public_key})
                connection.execute(text("INSERT INTO agents VALUES (:a,'Historical Agent','','active')"),
                                   {"a": registry_agent})
                connection.execute(text("INSERT INTO machines (uid,name,description,operating_system,status,registered_at)"
                                        " VALUES (:m,'Historical Machine','','Linux','active',now())"), {"m": registry_machine})
                for runtime_uid, association_uid in ((registry_runtime, registry_history),
                                                     (permit_runtime, permit_history)):
                    connection.execute(text("INSERT INTO agent_runtimes (uid,agent_uid,name,description,status)"
                                            " VALUES (:r,:a,:name,'','pending_enrollment')"),
                                       {"r": runtime_uid, "a": registry_agent, "name": str(runtime_uid)})
                    connection.execute(text("INSERT INTO runtime_machine_associations "
                                            "(uid,runtime_uid,machine_uid,started_at) VALUES (:h,:r,:m,now())"),
                                       {"h": association_uid, "r": runtime_uid, "m": registry_machine})
            with self.resources.transactions.transaction(read_only=True):
                source = self.resources.owner_security.current_database()
                expires = (self.resources.owner_sessions.now() + timedelta(minutes=10)).strftime(
                    "%Y-%m-%dT%H:%M:%SZ",
                )
            ready = {
                "version": 1, "installation_uid": str(installation), "owner_uid": str(owner),
                "initialized": True, "authority_epoch": 1, "database": measurement(source),
                "mode": "ready", "recovery_code_uid": str(paper), "recovery_code_verifier": "cb" * 32,
                "pending_operation_uid": None, "pending_authority_epoch": None,
            }

            def publish(path, state):
                stage = path.with_suffix(".tmp")
                stage.write_text(json.dumps(state), encoding="utf-8")
                stage.replace(path)

            def begin(client):
                response = client.post("/api/owner/session/begin", json={})
                self.assert_status(response, 200)
                return response.json()

            def assertion(fixture, started, count):
                challenge = started["options"]["challenge"]
                fixture.challenge = base64.urlsafe_b64decode(challenge + "=")
                return {"challenge_uid": started["challenge_uid"], "credential_id": encoded(fixture.id),
                        "credential": json.loads(fixture.assertion(count=count))}

            def pending(state, proof):
                return state | {
                    "mode": "recovery_pending", "pending_operation_uid": str(uuid4()),
                    "pending_authority_epoch": state["authority_epoch"] + 1,
                    "capability": {"verifier": sha256(proof).hexdigest(), "expires_at": expires},
                }

            def operation(client, action, state, proof, **extra):
                return client.post(
                    "/api/owner/operator/" + action,
                    headers={"Authorization": "Lighthouse-Operator " + encoded(proof)},
                    json={"operation_uid": state["pending_operation_uid"], **extra},
                )

            publish(control, ready)
            login_path = "/api/owner/session/finish"
            session_path = "/api/owner/session"
            def runtime_credentials(runtime, interval, epoch, *, not_before=None):
                return RuntimeCredential(self, ca, {
                    "runtime_uid": str(runtime), "machine_uid": str(registry_machine),
                    "association_uid": str(interval),
                }, installation, epoch, not_before=not_before)

            with original, original_runtime:
                response = original.post(login_path, json=assertion(old, begin(original), 1))
                self.assert_status(response, 200)
                bearer = response.json()["bearer"]
                stale_headers = {"Authorization": "Bearer " + bearer}
                self.assert_status(original.get(session_path, headers=stale_headers), 200)
                writes = OwnerWrites(self, original, old, bearer, 1)
                obsolete = runtime_credentials(registry_runtime, registry_history, 1)
                obsolete.register(writes, original_runtime)
                obsolete.enroll(writes, original_runtime)
                obsolete.open_session(original_runtime)
                permit_holder = runtime_credentials(permit_runtime, permit_history, 1)
                permit_holder.register(writes, original_runtime)
                permit = permit_holder.authorize(writes)
                if not restore:
                    stale_finish = assertion(old, begin(original), writes.count + 3)
                proof = bytes(range(32))
                if restore:
                    archive = str(folder / "historical.dump")
                    canary = sha256(b"synthetic excluded presence nonce").digest()
                    with self.connection() as connection:
                        inserted = connection.execute(text("""
                            INSERT INTO runtime_presence_challenges
                                (uid,presence_uid,intent_number,fingerprint,nonce_hash,public_nonce,issued_at,expires_at)
                            SELECT :uid,uid,1,:fingerprint,:digest,:nonce,now(),now()+interval '30 seconds'
                              FROM runtime_session_presence WHERE session_uid=:session
                            RETURNING uid
                        """), dict(uid=uuid4(), fingerprint="a"*64, digest=sha256(canary).digest(),
                                   nonce=canary, session=obsolete.session["uid"])).scalar_one()
                        self.assertIsNotNone(inserted)
                    self.admin_client("pg_dump", self.database_name, "--format=custom",
                                      "--exclude-table-data=public.runtime_presence_challenges", "--file", archive)
                    # A new synthetic signed-in Session gives the post-backup
                    # writes their own existing eight-grant budget.
                    new_count = writes.count + 1
                    fresh_login = original.post(login_path,json=assertion(old,begin(original),new_count))
                    self.assert_status(fresh_login,200)
                    writes = OwnerWrites(self,original,old,fresh_login.json()["bearer"],new_count)
                    stale_finish = assertion(old,begin(original),writes.count+6)
                    from src.backend.services.models.runtime_capabilities import CapabilityDocumentInput
                    doc = CapabilityDocumentInput(version=1, claims=[
                        {"name":"heartbeat","kind":"integration","description":"Synthetic restore declaration",
                         "source_kind":"owner","implementation_source":"fixture.v1","sample_uid":None},
                    ])
                    manifest_path = f"/api/agents/{registry_agent}/capability-manifest"
                    manifest_command = {"expected_revision_uid":None,"expected_high_water":0,
                                        "document":doc.model_dump(mode="json"),"document_digest":doc.digest().hex()}
                    lost_manifest = writes.write(manifest_path, manifest_command)
                    lost_report = dict(capability="heartbeat",claim_kind="integration",profile="manifest_structure_v1",
                        criterion="fixture_v1",criterion_version="v1",criterion_digest="a"*64,outcome="passed",
                        implementation_source="fixture.v1",reference="synthetic:report",evidence_digest="b"*64,
                        digest_source="measured",evidence_run_uid=str(uuid4()),producer="Fixture",verifier="Fixture runner",
                        tested_at=(datetime.now(UTC)-timedelta(seconds=1)).isoformat(),factors={})
                    lost_result = writes.write(
                        f"/api/capability-manifest-revisions/{lost_manifest['revision_uid']}/verifications",
                        {"expected_verification_uid":None,"report":lost_report},
                    )
                    mode_path = f"/api/runtimes/{registry_runtime}/participation-mode"
                    writes.write(mode_path,{"expected_version":0,"mode":"draining"})
                    # Consume a permit backed up as outstanding. Its new candidate
                    # key is known to the external inventory but absent in the dump.
                    consumed = permit_holder.send(original_runtime, ENROLL, permit)
                    self.assert_status(consumed, 200)
                    self.assertEqual(consumed.json()["state"], "candidate")
                    self.assertEqual(consumed.json()["fingerprint"], permit_holder.key_digest)
                    permit_holder.complete_enrollment(original_runtime, permit)
                    writes.write(f"/api/runtime-authentication-keys/{obsolete.binding['authentication_key_uid']}/revoke", {})
                    writes.write(f"/api/machine-certificates/{obsolete.target['machine_certificate_uid']}/revoke", {})
                    self.denied(source_pool, original_runtime, obsolete, permit_holder, permit, 401)
                    with self.connection() as connection:
                        self.assertTrue(connection.scalar(text(
                            "SELECT terminated_at IS NOT NULL FROM runtime_sessions WHERE uid=:uid"),
                            {"uid": obsolete.session["uid"]}))
                        self.assertTrue(connection.scalar(text(
                            "SELECT consumed_at IS NOT NULL FROM enrollment_authorizations WHERE uid=:uid"),
                            {"uid": permit["authorization_uid"]}))
                    self.assert_status(original.post(login_path, json=stale_finish), 200)
                    self.assert_status(original.get(session_path, headers=stale_headers), 401)
                    with self.connection() as connection:
                        connection.execute(text("UPDATE owner_authenticators SET revoked_at = now()"))
                        connection.execute(text("UPDATE installation_security SET authority_epoch = 2"))
                    ready = ready | {"authority_epoch": 2}
                    publish(control, ready)
                    intent = pending(ready, proof)
                    publish(folder / "restore-intent.json", intent)
                    self.assert_status(operation(original, "restore-prepare", intent, proof), 200)
                    self.assert_status(original.get(session_path, headers=stale_headers), 503)
                    latch = ready | {"mode": "recovery_required", "restore_intent_uid": intent["pending_operation_uid"]}
                    publish(control, latch)
                    self.assert_status(operation(original, "restore-status", intent, proof), 200)
                    self.assert_status(operation(original, "runtime-trust-inventory", intent, bytes(32), source="restore"),
                                       401)
                    exported = operation(original, "runtime-trust-inventory", intent, proof, source="restore")
                    self.assert_status(exported, 200)
                    self.assertEqual(exported.json()["version"], 2)
                    from src.backend.services.models.runtime_trust_inventory import parse_inventory
                    previous = exported.json() | {"version":1}
                    del previous["pass4"]
                    with self.assertRaises(ValueError):
                        parse_inventory(json.dumps(previous).encode())
                    self.assertEqual({row["runtime_uid"] for row in exported.json()["pass4"]["modes"]},
                                     {str(registry_runtime), str(permit_runtime)})
                    captured = exported.json() | {"allowlist": [permit_holder.fingerprint]}
                    self.assertEqual(captured["restore_intent_uid"], intent["pending_operation_uid"])
                    self.assertIsNone(captured["recovery_operation_uid"])
                    self.assertTrue(any(entry["fingerprint"] == permit_holder.key_digest
                                        for entry in captured["entries"]))
                    publish(folder / "runtime-trust-restore.json", captured)
                else:
                    latch = ready
                    recovery = pending(latch, proof)
                    publish(control, recovery)
                    self.denied(source_pool, original_runtime, obsolete, permit_holder, permit, 503)
            source_pool.dispose()

            if restore:
                self.admin_client("pg_restore", target_name, "--dbname", target_name,
                                  "--exit-on-error", "--single-transaction", archive)
            restored, cold_start, cold_runtime = self.clients(target_name, control, ca[1])
            with cold_start, cold_runtime:
                self.assert_status(cold_start.get(session_path, headers=stale_headers), 503)
                self.assert_status(cold_start.post(login_path, json=stale_finish), 503)
                self.assert_status(cold_start.get("/api/agents", headers=stale_headers), 503)
                self.assert_status(cold_start.post("/api/agents", headers=stale_headers, json={"name": "Denied"}), 503)
                self.denied(restored, cold_runtime, obsolete, permit_holder, permit, 503)
            with restored.open() as graph, graph.transactions.transaction(read_only=True):
                new = graph.owner_security.current_database()
                self.assertEqual(source == new, not restore)
                self.assertEqual(source.system_identifier, new.system_identifier)
                self.assertEqual(graph.owner_security.read().authority_epoch, 1)
                self.assertIsNone(graph.owner_sessions.by_verifier(digest_owner_bearer(bearer)).revoked_at)
                self.assertIsNotNone(graph.owner_ceremonies.credential(owner, old.id))
                if restore:
                    self.assertFalse(graph.runtime_enrollment.fingerprint_retired("runtime_key", permit_holder.key_digest))
            with restored.engine.begin() as connection:
                if restore:
                    self.assertEqual(connection.scalar(text("SELECT count(*) FROM runtime_presence_challenges")), 0)
                    self.assertTrue(connection.scalar(text(
                        "SELECT EXISTS(SELECT 1 FROM runtime_session_presence WHERE session_uid=:uid)"),
                        {"uid":obsolete.session["uid"]}))
                self.assertEqual(connection.scalar(text(
                    "SELECT state FROM runtime_authentication_keys WHERE fingerprint=:fp"),
                    {"fp": obsolete.key_digest}), "active")
                self.assertEqual(connection.scalar(text(
                    "SELECT state FROM machine_certificates WHERE fingerprint=:fp"),
                    {"fp": obsolete.fingerprint}), "active")
                self.assertTrue(connection.scalar(text(
                    "SELECT terminated_at IS NULL FROM runtime_sessions WHERE uid=:uid"),
                    {"uid": obsolete.session["uid"]}))
                self.assertTrue(connection.scalar(text(
                    "SELECT consumed_at IS NULL FROM enrollment_authorizations WHERE uid=:uid"),
                    {"uid": permit["authorization_uid"]}))
                self.assertFalse(connection.scalar(text(
                    "SELECT EXISTS(SELECT 1 FROM runtime_authentication_keys WHERE fingerprint=:fp)"),
                    {"fp": permit_holder.key_digest}))
            restored.dispose()

            reopened, restarted, restarted_runtime = self.clients(target_name, control, ca[1])
            with restarted, restarted_runtime:
                self.assert_status(restarted.get(session_path, headers=stale_headers), 503)
                self.assert_status(restarted.get("/api/machines", headers=stale_headers), 503)
                if restore:
                    try:
                        # Isolate the measured DB check from the latch and epoch checks.
                        publish(control, ready | {"authority_epoch": 1})
                        self.assert_status(restarted.get(session_path, headers=stale_headers), 503)
                        self.denied(reopened, restarted_runtime, obsolete, permit_holder, permit, 503)
                    finally:
                        publish(control, latch)
                    recovery = pending(latch | {"database": measurement(new)}, proof)
                    publish(control, recovery)
                    inventory_payload = captured | {"recovery_operation_uid": recovery["pending_operation_uid"]}
                else:
                    exported = operation(restarted, "runtime-trust-inventory", recovery, proof, source="recovery")
                    self.assert_status(exported, 200)
                    self.assertEqual(exported.json()["version"], 2)
                    from src.backend.services.models.runtime_trust_inventory import parse_inventory
                    previous = exported.json() | {"version":1}
                    del previous["pass4"]
                    with self.assertRaises(ValueError):
                        parse_inventory(json.dumps(previous).encode())
                    self.assertEqual(len(exported.json()["pass4"]["modes"]), 2)
                    inventory_payload = exported.json() | {"allowlist": [obsolete.fingerprint, permit_holder.fingerprint]}
                self.denied(reopened, restarted_runtime, obsolete, permit_holder, permit, 503)
                current = synthetic.OwnerWebAuthnTests()
                current.setUp()
                current.uid = owner
                result = operation(restarted, "begin", recovery, proof, mode="recovery_pending")
                self.assert_status(result, 200)
                current.challenge = base64.urlsafe_b64decode(result.json()["options"]["challenge"] + "=")
                result = operation(restarted, "register", recovery, proof,
                                   credential=json.loads(current.registration_response()))
                self.assert_status(result, 200)
                current.challenge = base64.urlsafe_b64decode(result.json()["options"]["challenge"] + "=")
                new_paper = str(uuid4())
                candidate = json.loads(current.assertion())
                self.assert_status(operation(restarted,"finish",recovery,proof,
                    credential=candidate,recovery_code_uid=new_paper),503)
                inventory = folder/"runtime-trust-recovery.json"
                publish(inventory, inventory_payload)
                result = operation(restarted, "finish", recovery, proof,
                                   credential=candidate, recovery_code_uid=new_paper)
                self.assert_status(result, 200)
                receipt = result.json()
                next_epoch = ready["authority_epoch"] + 1
                self.assertEqual(receipt["runtime_inventory_digest"],sha256(inventory.read_bytes()).hexdigest())
                self.assertEqual(operation(restarted,"receipt",recovery,proof).json(),receipt)
                self.assertEqual((receipt["owner_uid"], receipt["installation_uid"], receipt["next_epoch"],
                                  receipt["database"]["database_oid"], receipt["database"]["system_identifier"],
                                  receipt["recovery_code_uid"]),
                                 (str(owner), str(installation), next_epoch, new.database_oid,
                                  str(new.system_identifier), new_paper))
                self.assert_status(restarted.get(session_path, headers=stale_headers), 503)
                self.denied(reopened, restarted_runtime, obsolete, permit_holder, permit, 503)
                publish(control, ready | {"database": measurement(new), "authority_epoch": next_epoch,
                                         "recovery_code_uid": new_paper, "recovery_code_verifier": "ab" * 32})
                self.assert_status(restarted.get(session_path, headers=stale_headers), 401)
                self.assert_status(restarted.post(login_path, json=stale_finish), 401)
                self.denied(reopened, restarted_runtime, obsolete, permit_holder, permit, 401, epoch=next_epoch)
                result = restarted.post(login_path, json=assertion(current, begin(restarted), 2))
                self.assert_status(result, 200)
                status = restarted.get(session_path, headers={"Authorization": "Bearer " + result.json()["bearer"]})
                self.assert_status(status, 200)
                self.assertEqual(status.json()["owner_uid"], str(owner))
                headers = {"Authorization": "Bearer " + result.json()["bearer"]}
                agent = restarted.get(f"/api/agents/{registry_agent}", headers=headers)
                machine = restarted.get(f"/api/machines/{registry_machine}", headers=headers)
                runtime = restarted.get(f"/api/runtimes/{registry_runtime}", headers=headers)
                history = restarted.get(f"/api/runtimes/{registry_runtime}/machine-associations", headers=headers)
                for response in (agent, machine, runtime, history):
                    self.assert_status(response, 200)
                self.assertEqual(agent.json()["uid"], str(registry_agent))
                self.assertEqual(machine.json()["uid"], str(registry_machine))
                self.assertEqual(runtime.json()["status"],"suspended")
                self.assertEqual(agent.json()["status"],"suspended")
                self.assertEqual(machine.json()["status"],"suspended")
                self.assertEqual(history.json()[0]["close_reason"],"recovery")
                self.assertEqual(history.json()[0]["uid"], str(registry_history))
                self.assertEqual(history.json()[0]["machine_uid"], str(registry_machine))
                with reopened.open() as graph, graph.transactions.transaction(read_only=True):
                    cutoff = graph.runtime_trust.cutoff(next_epoch)
                self.assertIsNotNone(cutoff)
                writes = OwnerWrites(self, restarted, current, result.json()["bearer"], 2)
                if restore:
                    recovered_mode = restarted.get(mode_path,headers=headers)
                    self.assert_status(recovered_mode,200)
                    self.assertEqual(recovered_mode.json()["mode"],"draining")
                    self.assertEqual(recovered_mode.json()["recovery_uid"], recovery["pending_operation_uid"])
                    self.assert_status(restarted.get(manifest_path,headers=headers),404)
                    with reopened.engine.begin() as connection:
                        gaps = connection.scalar(text("SELECT pass4_gaps FROM runtime_recovery_receipts WHERE uid=:uid"),
                                                 {"uid":recovery["pending_operation_uid"]})
                        self.assertEqual(gaps["manifest_heads"][0]["revision_uid"], lost_manifest["revision_uid"])
                        self.assertEqual(gaps["verification_heads"][0]["uid"], lost_result["uid"])
                    reconfirmed = writes.write(manifest_path,manifest_command)
                    self.assertEqual(reconfirmed["manifest_uid"],lost_manifest["manifest_uid"])
                    self.assertNotEqual(reconfirmed["revision_uid"],lost_manifest["revision_uid"])
                    self.assertEqual(reconfirmed["ordinal"],lost_manifest["ordinal"]+1)
                    new_count = writes.count + 1
                    renewed = restarted.post(login_path,json=assertion(current,begin(restarted),new_count))
                    self.assert_status(renewed,200)
                    headers = {"Authorization":"Bearer " + renewed.json()["bearer"]}
                    writes = OwnerWrites(self,restarted,current,renewed.json()["bearer"],new_count)
                for group, uid in (("agents", registry_agent), ("machines", registry_machine),
                                   ("runtimes", registry_runtime)):
                    writes.write(f"/api/{group}/{uid}/reactivate", {})
                self.assertEqual(restarted.get(f"/api/runtimes/{registry_runtime}", headers=headers).json()["status"],
                                 "pending_enrollment")
                if restore:
                    self.assertEqual(restarted.get(mode_path,headers=headers).json()["mode"],"draining")
                interval = writes.write(f"/api/runtimes/{registry_runtime}/machine-associations",
                                        {"machine_uid": str(registry_machine)})["uid"]
                self.assertNotEqual(interval, str(registry_history))
                writes.write(f"/api/machines/{registry_machine}/certificates",
                             {"certificate_chain": obsolete.certificate}, expected=409)
                # X.509 encodes whole seconds. Wait for the first representable
                # notBefore strictly after the database's recovery cutoff.
                not_before = cutoff.replace(microsecond=0) + timedelta(seconds=1)
                sleep(max(0, (not_before - datetime.now(UTC)).total_seconds()))
                fresh = runtime_credentials(registry_runtime, interval, next_epoch, not_before=not_before)
                fresh.register(writes, restarted_runtime)
                new_permit = fresh.authorize(writes)
                before_reuse = authority_snapshot(reopened)
                historical_spkis = [base64.b64encode(obsolete.spki).decode("ascii")]
                if restore:
                    historical_spkis.append(permit["public_spki"])
                for spki in historical_spkis:
                    reused = fresh.send(restarted_runtime, ENROLL, new_permit | {"public_spki": spki})
                    self.assert_status(reused, 401)
                    self.assertEqual(reused.json(), {"code": "runtime_proof_rejected"})
                self.assertEqual(authority_snapshot(reopened), before_reuse)
                fresh.enroll(writes, restarted_runtime, permit=new_permit)
                fresh.open_session(restarted_runtime)
                self.assertNotEqual(fresh.session["uid"], obsolete.session["uid"])
                self.assertEqual(fresh.session["fence"]["authority_epoch"], next_epoch)
                with reopened.engine.begin() as connection:
                    self.assertEqual(connection.scalar(text(
                        "SELECT uid FROM runtime_sessions WHERE terminated_at IS NULL")), UUID(fresh.session["uid"]))
                    self.assertTrue(connection.scalar(text(
                        "SELECT revoked_at IS NOT NULL FROM enrollment_authorizations WHERE uid=:uid"),
                        {"uid": permit["authorization_uid"]}))
                self.denied(reopened, restarted_runtime, obsolete, permit_holder, permit, 401, epoch=next_epoch)
            with reopened.open() as graph, graph.transactions.transaction(read_only=True):
                self.assertIsNotNone(graph.owner_sessions.by_verifier(digest_owner_bearer(bearer)).revoked_at)
                self.assertIsNone(graph.owner_ceremonies.credential(owner, old.id))
                self.assertEqual(graph.owner_ceremonies.active_credentials(owner), (current.id,))
                self.assertTrue(graph.runtime_enrollment.fingerprint_retired("runtime_key", obsolete.key_digest))
                self.assertTrue(graph.runtime_enrollment.fingerprint_retired("machine_certificate", obsolete.fingerprint))
                self.assertTrue(graph.runtime_enrollment.fingerprint_retired("machine_certificate", permit_holder.fingerprint))
                if restore:
                    self.assertTrue(graph.runtime_enrollment.fingerprint_retired("runtime_key", permit_holder.key_digest))
