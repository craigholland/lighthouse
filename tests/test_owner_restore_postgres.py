"""Prove the Owner recovery fence against a real historical PostgreSQL backup."""

import base64
import json
import os
import shutil
import subprocess
import unittest
from datetime import timedelta
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import make_url

from src.backend.infrastructure.database.sqlalchemy.session import Database
from src.backend.services.api.owner_api import configure_owner_api
from src.backend.services.api.registry_api import configure_registry
from src.backend.services.owner_session_authority import digest_owner_bearer
from tests.postgres_fixtures import PostgresTestCase
from tests import test_owner_webauthn as synthetic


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

    def client(self, database, path):
        """Use the actual Owner middleware and a new runtime connection pool."""
        runtime = Database(make_url(self.url).set(database=database, username="lighthouse_runtime"))
        self.addCleanup(runtime.dispose)
        app = FastAPI()
        app.state.database = runtime
        configure_registry(app, runtime)
        configure_owner_api(app, path)
        return runtime, TestClient(app, base_url="https://127.0.0.1")

    def assert_status(self, response, expected):
        """Avoid including a token-bearing response body in failure output."""
        self.assertEqual(response.status_code, expected)

    def test_restored_backup_cannot_revive_old_authority(self):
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
            _, original = self.client(self.database_name, control)
            old = synthetic.OwnerWebAuthnTests()
            old.setUp()
            owner, installation, paper = old.uid, uuid4(), uuid4()
            old_credential = old.register()
            registry_agent, registry_machine, registry_runtime, registry_history = [uuid4() for _ in range(4)]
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
                connection.execute(text("INSERT INTO agent_runtimes (uid,agent_uid,name,description,status)"
                                        " VALUES (:r,:a,'Historical Runtime','','pending_enrollment')"),
                                   {"r": registry_runtime, "a": registry_agent})
                connection.execute(text("INSERT INTO runtime_machine_associations "
                                        "(uid,runtime_uid,machine_uid,started_at) VALUES (:h,:r,:m,now())"),
                                   {"h": registry_history, "r": registry_runtime, "m": registry_machine})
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
            with original:
                response = original.post(login_path, json=assertion(old, begin(original), 1))
                self.assert_status(response, 200)
                bearer = response.json()["bearer"]
                stale_headers = {"Authorization": "Bearer " + bearer}
                self.assert_status(original.get(session_path, headers=stale_headers), 200)
                stale_finish = assertion(old, begin(original), 2)
                archive = str(folder / "historical.dump")
                self.admin_client("pg_dump", self.database_name, "--format=custom", "--file", archive)
                self.assert_status(original.post(login_path, json=stale_finish), 200)
                self.assert_status(original.get(session_path, headers=stale_headers), 401)
                # Model authority withdrawn since this backup, before preparing restoration.
                with self.connection() as connection:
                    connection.execute(text("UPDATE owner_authenticators SET revoked_at = now()"))
                    connection.execute(text("UPDATE installation_security SET authority_epoch = 2"))
                    connection.execute(text("""
                        INSERT INTO runtime_credential_retirements
                            (uid,kind,fingerprint,source_operation_uid,source_epoch,retired_at,reason)
                        VALUES (:uid,'runtime_key',repeat('f',64),:op,1,now(),'owner_recovery')
                        """),{"uid":uuid4(),"op":uuid4()})
                ready = ready | {"authority_epoch": 2}
                publish(control, ready)
                proof = bytes(range(32))
                intent = pending(ready, proof)
                publish(folder / "restore-intent.json", intent)
                self.assert_status(operation(original, "restore-prepare", intent, proof), 200)
                self.assert_status(original.get(session_path, headers=stale_headers), 503)
                latch = ready | {"mode":"recovery_required","restore_intent_uid":intent["pending_operation_uid"]}
                publish(control, latch)
                self.assert_status(operation(original, "restore-status", intent, proof), 200)
                denied = operation(original,"runtime-trust-inventory",intent,bytes(32),source="restore")
                self.assert_status(denied,401)
                exported = operation(original,"runtime-trust-inventory",intent,proof,source="restore")
                self.assert_status(exported,200)
                captured = exported.json() | {"allowlist":["e"*64]}
                self.assertEqual(captured["restore_intent_uid"],intent["pending_operation_uid"])
                self.assertIsNone(captured["recovery_operation_uid"])
                publish(folder/"runtime-trust-restore.json",captured)
            self.admin_client("pg_restore", target_name, "--dbname", target_name,
                              "--exit-on-error", "--single-transaction", archive)
            restored, cold_start = self.client(target_name, control)
            with cold_start:
                # First request before reconciliation: the old snapshot carries a valid bearer.
                self.assert_status(cold_start.get(session_path, headers=stale_headers), 503)
                self.assert_status(cold_start.post(login_path, json=stale_finish), 503)
                self.assert_status(cold_start.get("/api/agents", headers=stale_headers), 503)
                self.assert_status(cold_start.post("/api/agents", headers=stale_headers, json={"name": "Denied"}), 503)
                self.assertEqual(cold_start.get("/api/owner/recovery/status").json(),
                                 {"status": "recovery_required"})
            with restored.open() as graph, graph.transactions.transaction(read_only=True):
                new = graph.owner_security.current_database()
                self.assertNotEqual(source, new)
                self.assertEqual(source.system_identifier, new.system_identifier)
                self.assertNotEqual(source.database_oid, new.database_oid)
                self.assertEqual(graph.owner_security.read().authority_epoch, 1)
                self.assertIsNone(graph.owner_sessions.by_verifier(digest_owner_bearer(bearer)).revoked_at)
                self.assertIsNotNone(graph.owner_ceremonies.credential(owner, old.id))

            _, restarted = self.client(target_name, control)
            with restarted:
                self.assert_status(restarted.get(session_path, headers=stale_headers), 503)
                self.assert_status(restarted.get("/api/machines", headers=stale_headers), 503)
                try:
                    # Isolate the measured DB check from the latch and epoch checks.
                    publish(control, ready | {"authority_epoch": 1})
                    self.assert_status(restarted.get(session_path, headers=stale_headers), 503)
                finally:
                    publish(control, latch)
                recovery = pending(latch | {"database": measurement(new)}, proof)
                publish(control, recovery)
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
                publish(inventory,captured | {"recovery_operation_uid":recovery["pending_operation_uid"]})
                result = operation(restarted, "finish", recovery, proof,
                                   credential=candidate, recovery_code_uid=new_paper)
                self.assert_status(result, 200)
                receipt = result.json()
                self.assertEqual(receipt["runtime_inventory_digest"],sha256(inventory.read_bytes()).hexdigest())
                self.assertEqual(operation(restarted,"receipt",recovery,proof).json(),receipt)
                self.assertEqual((receipt["owner_uid"], receipt["installation_uid"], receipt["next_epoch"],
                                  receipt["database"]["database_oid"], receipt["database"]["system_identifier"],
                                  receipt["recovery_code_uid"]),
                                 (str(owner), str(installation), 3, new.database_oid,
                                  str(new.system_identifier), new_paper))
                self.assert_status(restarted.get(session_path, headers=stale_headers), 503)
                publish(control, ready | {"database": measurement(new), "authority_epoch": 3,
                                         "recovery_code_uid": new_paper, "recovery_code_verifier": "ab" * 32})
                self.assert_status(restarted.get(session_path, headers=stale_headers), 401)
                self.assert_status(restarted.post(login_path, json=stale_finish), 401)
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
            with restored.open() as graph, graph.transactions.transaction(read_only=True):
                self.assertIsNotNone(graph.owner_sessions.by_verifier(digest_owner_bearer(bearer)).revoked_at)
                self.assertIsNone(graph.owner_ceremonies.credential(owner, old.id))
                self.assertEqual(graph.owner_ceremonies.active_credentials(owner), (current.id,))
                self.assertTrue(graph.runtime_enrollment.fingerprint_retired("runtime_key","f"*64))
                self.assertTrue(graph.runtime_enrollment.fingerprint_retired("machine_certificate","e"*64))
