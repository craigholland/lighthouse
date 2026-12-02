"""Exercise the protected journal with the actual disposable PostgreSQL role."""

import base64
import json
import os
import time
import unittest
from dataclasses import replace
from datetime import timedelta
from hashlib import sha256
from types import SimpleNamespace
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError

from src.backend.domain.errors.owner_security import OwnerAuthorizationError, OwnerHeldOperationError, OwnerRecoveryRequiredError
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.owner_ceremony import OwnerLoginChallenge
from src.backend.domain.owner_session import OwnerSession
from src.backend.domain.owner_security import OperatorCapability, ProtectedOwnerState, ReadyOwnerControl, SecurityMode
from src.backend.infrastructure.database.sqlalchemy.session import Database
from src.backend.infrastructure.adapters.owner_webauthn import OwnerWebAuthn
from src.backend.services.owner_enrollment import OwnerEnrollment
from src.backend.domain.runtime_trust_inventory import RuntimeTrustInventory
from src.backend.services.models.runtime_trust_inventory import inventory_bytes,parse_inventory
from src.backend.services.runtime_trust_recovery import RuntimeTrustRecovery
from src.backend.services.owner_operator import OwnerOperator
from src.backend.services.owner_admission import require_ready_installation
from src.backend.services.owner_restore_fence import OwnerRestoreFence
from tests.postgres_fixtures import PostgresTestCase
from tests import test_owner_webauthn as synthetic


@unittest.skipUnless(os.environ.get("LIGHTHOUSE_TEST_OWNER_RUNTIME") == "1", "requires disposable runtime role")
class OwnerOperatorPostgresTests(PostgresTestCase):
    def setUp(self):
        super().setUp()
        self.runtime = Database(make_url(self.url).set(username="lighthouse_runtime"))
        self.addCleanup(self.runtime.dispose)
        self.proof = bytes(range(32))

    def snapshot(self, graph, mode, *, epoch=1, installation=None, owner=None):
        with graph.transactions.transaction(read_only=True):
            identity = graph.owner_security.current_database()
            now = graph.owner_sessions.now()
        bootstrap = mode is SecurityMode.BOOTSTRAP_PENDING
        return ProtectedOwnerState(
            installation or uuid4(), owner or uuid4(), epoch, identity, mode,
            None if bootstrap else uuid4(), None if bootstrap else bytes(reversed(self.proof)),
            uuid4(), epoch + int(not bootstrap),
            OperatorCapability(sha256(self.proof).digest(), now + timedelta(minutes=14)),
        )

    def operator(self, graph, current_snapshot, audit=None):
        def read_control():
            self.assertEqual(self.runtime.engine.pool.checkedout(), 0)
            return current_snapshot[0]
        return OwnerOperator(
            SimpleNamespace(read_protected=read_control), graph.owner_security,
            graph.owner_operator, graph.owner_sessions, audit or graph.owner_audit, graph.transactions,
        )

    def test_bootstrap_serializes_exact_resume_without_creating_owner(self):
        with self.runtime.open() as graph:
            snapshot = self.snapshot(graph, SecurityMode.BOOTSTRAP_PENDING)
            current = [snapshot]
            service = self.operator(graph, current)
            uid = snapshot.pending_operation_uid
            with self.assertRaises(OwnerAuthorizationError):
                service.prepare(uid, bytes(32), mode=snapshot.mode)
            admitted = service.prepare(uid, self.proof, mode=snapshot.mode)
            self.assertEqual(service.prepare(uid, self.proof, mode=snapshot.mode), admitted)
            with graph.transactions.transaction(read_only=True):
                persisted = graph.owner_operator.read(uid)
                self.assertEqual(persisted.binding, admitted)
                self.assertEqual(persisted.capability, snapshot.capability)
                self.assertIsNone(persisted.committed_at)
                self.assertIsNone(graph.owner_security.read())
            current[0] = replace(snapshot, pending_operation_uid=uuid4())
            with self.assertRaises(OwnerHeldOperationError):
                service.prepare(current[0].pending_operation_uid, self.proof, mode=snapshot.mode)
        with self.runtime.engine.begin() as connection:
            self.assertEqual(connection.scalar(text("SELECT count(*) FROM public.owners")), 0)
            self.assertEqual(connection.execute(text(
                "SELECT kind, actor, actor_uid, outcome FROM public.audit_events"
            )).one(), ("bootstrap", "operator", None, "admitted"))
        for statement in (
            "UPDATE public.owner_operator_operations SET expires_at=expires_at",
            "UPDATE public.owner_operator_operations SET prior_epoch=prior_epoch",
            "DELETE FROM public.owner_operator_operations",
            "TRUNCATE public.owner_operator_operations",
        ):
            with self.assertRaises(DBAPIError) as rejected, self.runtime.engine.begin() as connection:
                connection.execute(text(statement))
            self.assertEqual(rejected.exception.orig.sqlstate, "42501")

    def test_bootstrap_has_conflicting_lock_even_without_installation_row(self):
        with self.runtime.open() as graph, graph.transactions.transaction():
            graph.owner_operator.serialize()
            self.assertIsNone(graph.owner_security.read())
            with self.assertRaises(DBAPIError) as held, self.runtime.engine.begin() as other:
                other.execute(text("SET LOCAL lock_timeout = '100ms'"))
                other.execute(text("SELECT pg_catalog.pg_advisory_xact_lock(1279870792, 1)"))
            self.assertEqual(held.exception.orig.sqlstate, "55P03")
        with self.runtime.open() as graph, graph.transactions.transaction():
            graph.owner_operator.serialize()

    def test_recovery_gate_and_audit_rollback_together(self):
        owner, installation = uuid4(), uuid4()
        with self.runtime.engine.begin() as connection:
            connection.execute(text("INSERT INTO public.owners (uid) VALUES (:owner)"), {"owner": owner})
            connection.execute(text("""
                INSERT INTO public.installation_security (uid, owner_uid, authority_epoch, mode)
                VALUES (:installation, :owner, 1, 'ready')
            """), {"installation": installation, "owner": owner})
        with self.runtime.open() as graph:
            snapshot = self.snapshot(graph, SecurityMode.RECOVERY_PENDING, epoch=2,
                                     installation=installation, owner=owner)
            current = [snapshot]
            # Historical restored database epoch (1) must not become the new epoch source (2).
            def fail_audit(_):
                raise PersistenceError()
            failing = self.operator(graph, current, SimpleNamespace(append=fail_audit))
            with self.assertRaises(PersistenceError):
                failing.prepare(snapshot.pending_operation_uid, self.proof, mode=snapshot.mode)
            with graph.transactions.transaction(read_only=True):
                self.assertEqual(graph.owner_security.read().mode, SecurityMode.READY)
                self.assertIsNone(graph.owner_operator.pending())
            accepted = self.operator(graph, current).prepare(snapshot.pending_operation_uid, self.proof,
                                                             mode=snapshot.mode)
            self.assertEqual((accepted.prior_epoch, accepted.next_epoch), (2, 3))
            with graph.transactions.transaction(read_only=True):
                guard = graph.owner_security.read()
                self.assertEqual((guard.mode, guard.authority_epoch), (SecurityMode.RECOVERY_PENDING, 1))
        with self.runtime.engine.begin() as connection:
            self.assertEqual(connection.execute(text("SELECT kind, outcome FROM public.audit_events")).one(),
                             ("recovery", "admitted"))

    def enrollment(self, graph, control, verify=None, *, runtime_recovery=None):
        return OwnerEnrollment(
            SimpleNamespace(read_protected=lambda: control[0]), graph.owner_security,
            graph.owner_operator, graph.owner_sessions, graph.owner_audit, graph.transactions,
            graph.owner_ceremonies, verify or OwnerWebAuthn(),runtime_recovery=runtime_recovery,
        )

    @staticmethod
    def challenge(options):
        return base64.urlsafe_b64decode(json.loads(options)["challenge"] + "=")

    def test_signed_bootstrap_and_guarded_read_only_receipt(self):
        with self.runtime.open() as graph:
            state = self.snapshot(graph, SecurityMode.BOOTSTRAP_PENDING)
            control = [state]
            implementation = OwnerWebAuthn()

            def outside_crypto(method):
                def invoke(*args):
                    self.assertEqual(self.runtime.engine.pool.checkedout(), 0)
                    return method(*args)
                return invoke

            verify = SimpleNamespace(
                registration_options=outside_crypto(implementation.registration_options),
                assertion_options=outside_crypto(implementation.assertion_options),
                verify_registration=outside_crypto(implementation.verify_registration),
                verify_assertion=outside_crypto(implementation.verify_assertion),
            )
            service = self.enrollment(graph, control, verify)
            uid = state.pending_operation_uid
            fixture = synthetic.OwnerWebAuthnTests()
            fixture.setUp()
            fixture.uid = state.owner_uid
            options = service.begin(uid, self.proof, mode=state.mode)
            fixture.challenge = self.challenge(options)
            registration = fixture.registration_response()
            fixture.challenge = self.challenge(service.register(uid, self.proof, registration))
            with self.assertRaises(OwnerHeldOperationError):
                service.register(uid, self.proof, registration)
            with graph.transactions.transaction(read_only=True):
                self.assertIsNone(graph.owner_security.read())
            new_recovery = uuid4()
            receipt = service.finish(uid, self.proof, fixture.assertion(), new_recovery)
            self.assertEqual(service.receipt(uid, self.proof), receipt)
            self.assertEqual(receipt.recovery_code_uid, new_recovery)
            with self.assertRaises(OwnerAuthorizationError):
                service.receipt(uid, bytes(32))
            with self.assertRaises(OwnerHeldOperationError):
                service.finish(uid, self.proof, fixture.assertion(), uuid4())
            with graph.transactions.transaction(read_only=True):
                guard = graph.owner_security.read()
                self.assertEqual((guard.owner_uid, guard.mode, guard.authority_epoch),
                                 (state.owner_uid, SecurityMode.READY, 1))
                self.assertEqual(graph.owner_ceremonies.active_credentials(state.owner_uid), (fixture.id,))
            with self.runtime.engine.begin() as connection:
                self.assertEqual(connection.scalar(text("SELECT count(*) FROM public.owner_sessions")), 0)
                self.assertEqual(connection.execute(text(
                    "SELECT actor, outcome FROM public.audit_events ORDER BY occurred_at"
                )).all(), [("operator", "admitted"), ("owner", "succeeded")])

    def test_bad_registration_burns_attempt_without_creating_authority(self):
        with self.runtime.open() as graph:
            state = self.snapshot(graph, SecurityMode.BOOTSTRAP_PENDING)
            service = self.enrollment(graph, [state])
            uid = state.pending_operation_uid
            service.begin(uid, self.proof, mode=state.mode)
            with self.assertRaises(OwnerAuthorizationError):
                service.register(uid, self.proof, b"not a registration")
            with self.assertRaises(OwnerHeldOperationError):
                service.begin(uid, self.proof, mode=state.mode)
            with graph.transactions.transaction(read_only=True):
                self.assertIsNone(graph.owner_security.read())
            with self.runtime.engine.begin() as connection:
                self.assertEqual(connection.execute(text(
                    "SELECT actor, reason FROM public.audit_events WHERE outcome='denied'"
                )).one(), ("unverified", "invalid_proof"))

    def test_signed_recovery_preserves_identity_and_retires_restored_authority(self):
        owner, installation = uuid4(), uuid4()
        with self.runtime.engine.begin() as connection:
            connection.execute(text("INSERT INTO public.owners (uid) VALUES (:owner)"), {"owner": owner})
            connection.execute(text("""
                INSERT INTO public.installation_security (uid, owner_uid, authority_epoch, mode)
                VALUES (:installation, :owner, 1, 'ready')
            """), {"installation": installation, "owner": owner})
            connection.execute(text("""
                INSERT INTO public.owner_authenticators (uid, owner_uid, credential_id, public_key, sign_count)
                VALUES (:uid, :owner, :cid, :key, 2)
            """), {"uid": uuid4(), "owner": owner, "cid": bytes([3]), "key": bytes([2])})
        with self.runtime.open() as graph:
            state = self.snapshot(graph, SecurityMode.RECOVERY_PENDING, epoch=2,
                                  installation=installation, owner=owner)
            old_session_digest, old_challenge_uid = bytes([5] * 32), uuid4()
            with graph.transactions.transaction():
                now = graph.owner_sessions.now()
                graph.owner_sessions.replace(OwnerSession(uuid4(), owner, 1, now, now), old_session_digest)
                graph.owner_ceremonies.issue(OwnerLoginChallenge(
                    old_challenge_uid, owner, 1, bytes(32), now, now + timedelta(minutes=2),
                ))
            uid = state.pending_operation_uid
            restore = uuid4()
            state = replace(state,restore_intent_uid=restore)
            captured = RuntimeTrustInventory(installation,owner,state.database,state.authority_epoch,
                restore,restore,None,now,(),())
            final = replace(captured,recovery_operation_uid=uid)
            evidence = [None]
            def read_inventory():
                if evidence[0] is None:
                    raise OwnerRecoveryRequiredError()
                return parse_inventory(inventory_bytes(evidence[0]))
            runtime_recovery = RuntimeTrustRecovery(graph.runtime_trust,graph.registry,
                SimpleNamespace(read=read_inventory),
                SimpleNamespace(read=lambda:parse_inventory(inventory_bytes(captured))))
            service = self.enrollment(graph,[state],runtime_recovery=runtime_recovery)
            fixture = synthetic.OwnerWebAuthnTests()
            fixture.setUp()
            fixture.uid = owner
            fixture.challenge = self.challenge(service.begin(uid, self.proof, mode=state.mode))
            fixture.challenge = self.challenge(service.register(uid, self.proof, fixture.registration_response()))
            with self.assertRaises(OwnerAuthorizationError):
                service.finish(uid, self.proof, fixture.assertion(), state.recovery_code_uid)
            with self.assertRaises(OwnerRecoveryRequiredError):
                service.finish(uid,self.proof,fixture.assertion(),uuid4())
            evidence[0] = final
            receipt = service.finish(uid, self.proof, fixture.assertion(), uuid4())
            self.assertEqual((receipt.binding.owner_uid, receipt.binding.next_epoch), (owner, 3))
            self.assertEqual(receipt.runtime_inventory_digest,parse_inventory(inventory_bytes(final))[1])
            self.assertEqual(service.receipt(uid,self.proof),receipt)
            evidence[0] = replace(final,allowlist=("f"*64,))
            with self.assertRaises(OwnerRecoveryRequiredError):
                service.receipt(uid,self.proof)
            with graph.transactions.transaction(read_only=True):
                guard = graph.owner_security.read()
                self.assertEqual((guard.installation_uid, guard.owner_uid, guard.authority_epoch),
                                 (installation, owner, 3))
                self.assertIsNotNone(graph.owner_sessions.by_verifier(old_session_digest).revoked_at)
                self.assertIsNotNone(graph.owner_ceremonies.challenge(old_challenge_uid).consumed_at)
                self.assertEqual(graph.owner_ceremonies.active_credentials(owner), (fixture.id,))
                self.assertIsNone(graph.owner_ceremonies.credential(owner, bytes([3])))

    def test_restore_guard_is_audited_and_blocks_before_external_latch(self):
        owner, installation = uuid4(), uuid4()
        with self.runtime.engine.begin() as connection:
            connection.execute(text("INSERT INTO public.owners (uid) VALUES (:owner)"), {"owner": owner})
            connection.execute(text("""
                INSERT INTO public.installation_security (uid, owner_uid, authority_epoch, mode)
                VALUES (:installation, :owner, 2, 'ready')
            """), {"installation": installation, "owner": owner})
        with self.runtime.open() as graph:
            intent = self.snapshot(graph, SecurityMode.RECOVERY_PENDING, epoch=2,
                                   installation=installation, owner=owner)
            current = replace(intent, mode=SecurityMode.READY, pending_operation_uid=None,
                              pending_authority_epoch=None, capability=None)
            control, separate_intent = [current], [intent]

            def read_box(box):
                self.assertEqual(self.runtime.engine.pool.checkedout(), 0)
                return box[0]

            def service(audit):
                return OwnerRestoreFence(
                    SimpleNamespace(read_protected=lambda: read_box(control)),
                    SimpleNamespace(read_protected=lambda: read_box(separate_intent)),
                    graph.owner_security, graph.owner_sessions, audit, graph.transactions,
                )

            fence = service(graph.owner_audit)
            uid = intent.pending_operation_uid
            with self.assertRaises(OwnerAuthorizationError):
                fence.prepare(uid, bytes(32))
            with self.assertRaises(OwnerHeldOperationError):
                fence.receipt(uid, self.proof)
            separate_intent[0] = replace(intent, recovery_code_uid=uuid4())
            with self.assertRaises(OwnerAuthorizationError):
                fence.prepare(uid, self.proof)
            separate_intent[0] = intent

            def fail_audit(_):
                raise PersistenceError()
            with self.assertRaises(PersistenceError):
                service(SimpleNamespace(append=fail_audit)).prepare(uid, self.proof)
            with graph.transactions.transaction(read_only=True):
                require_ready_installation(
                    ReadyOwnerControl(installation, owner, 2, current.database),
                    graph.owner_security.read(),
                )
            prepared = fence.prepare(uid, self.proof)
            self.assertEqual(prepared.mode, SecurityMode.RECOVERY_REQUIRED)
            self.assertEqual(fence.receipt(uid, self.proof), prepared)
            with self.assertRaises(OwnerHeldOperationError):
                fence.prepare(uid, self.proof)
            with graph.transactions.transaction(read_only=True):
                with self.assertRaises(OwnerRecoveryRequiredError):
                    require_ready_installation(
                        ReadyOwnerControl(installation, owner, 2, current.database),
                        graph.owner_security.read(),
                    )
            control[0] = replace(current, mode=SecurityMode.RECOVERY_REQUIRED)
            self.assertEqual(fence.receipt(uid, self.proof), prepared)
            with self.assertRaises(OwnerHeldOperationError):
                fence.trust_inventory(uid,self.proof,trust=graph.runtime_trust,registry=graph.registry)
            control[0] = replace(control[0],restore_intent_uid=uid)
            capture = fence.trust_inventory(uid,self.proof,trust=graph.runtime_trust,registry=graph.registry)
            self.assertEqual((capture.restore_intent_uid,capture.source_epoch,capture.source_database),
                             (uid,2,current.database))
            self.assertIsNone(capture.recovery_operation_uid)
            separate_intent[0] = replace(intent, pending_operation_uid=uuid4())
            with self.assertRaises(OwnerAuthorizationError):
                fence.receipt(separate_intent[0].pending_operation_uid, self.proof)
        with self.runtime.engine.begin() as connection:
            self.assertEqual(connection.execute(text("SELECT kind, outcome FROM public.audit_events")).all(),
                             [("restore_latch", "succeeded")])

    def test_only_exact_expired_uncommitted_operation_can_be_retired(self):
        with self.runtime.open() as graph:
            state = self.snapshot(graph, SecurityMode.BOOTSTRAP_PENDING)
            with graph.transactions.transaction(read_only=True):
                now = graph.owner_sessions.now()
            state = replace(state, capability=replace(state.capability, expires_at=now + timedelta(seconds=3)))
            current = [state]
            service = self.operator(graph, current)
            uid = state.pending_operation_uid
            admitted = service.prepare(uid, self.proof, mode=state.mode)
            with self.assertRaises(OwnerHeldOperationError):
                service.abandon_expired(uid, self.proof)
            with self.assertRaises(OwnerAuthorizationError):
                service.abandon_expired(uid, bytes(32))
            time.sleep(3.05)
            self.assertEqual(service.abandon_expired(uid, self.proof), admitted)
            self.assertEqual(service.abandon_expired(uid, self.proof), admitted)
            with graph.transactions.transaction(read_only=True):
                self.assertIsNone(graph.owner_security.read())
                self.assertIsNone(graph.owner_operator.pending())
                row = graph.owner_operator.read(uid)
                self.assertIsNone(row.committed_at)
                self.assertGreaterEqual(row.abandoned_at, state.capability.expires_at)
            current[0] = self.snapshot(graph, SecurityMode.BOOTSTRAP_PENDING)
            second = service.prepare(current[0].pending_operation_uid, self.proof, mode=state.mode)
            self.assertNotEqual(second.operation_uid, uid)
        with self.runtime.engine.begin() as conn:
            self.assertEqual(conn.scalar(text(
                "SELECT count(*) FROM public.audit_events WHERE kind = 'operator_abandoned'"
            )), 1)

    def test_signed_nonrestore_capture_uses_pending_guard_and_exact_inventory_digest(self):
        owner, installation = uuid4(), uuid4()
        with self.runtime.engine.begin() as conn:
            conn.execute(text("INSERT INTO public.owners(uid) VALUES(:owner)"),{"owner":owner})
            conn.execute(text("""
                INSERT INTO public.installation_security(uid,owner_uid,authority_epoch,mode)
                VALUES(:installation,:owner,1,'ready')
                """),{"owner":owner,"installation":installation})
        with self.runtime.open() as graph:
            state = self.snapshot(graph,SecurityMode.RECOVERY_PENDING,epoch=1,installation=installation,owner=owner)
            uid = state.pending_operation_uid
            captured = self.operator(graph,[state]).trust_inventory(
                uid,self.proof,trust=graph.runtime_trust,registry=graph.registry,
            )
            self.assertEqual(captured.recovery_operation_uid,uid)
            self.assertIsNone(captured.restore_intent_uid)
            checked = parse_inventory(inventory_bytes(captured))
            def no_restore():
                self.fail("Non-restore recovery must not load a restore capture")
            recovery = RuntimeTrustRecovery(graph.runtime_trust,graph.registry,
                SimpleNamespace(read=lambda:checked),SimpleNamespace(read=no_restore))
            service = self.enrollment(graph,[state],runtime_recovery=recovery)
            fixture = synthetic.OwnerWebAuthnTests()
            fixture.setUp()
            fixture.uid = owner
            fixture.challenge = self.challenge(service.begin(uid,self.proof,mode=state.mode))
            fixture.challenge = self.challenge(service.register(uid,self.proof,fixture.registration_response()))
            receipt = service.finish(uid,self.proof,fixture.assertion(),uuid4())
            self.assertEqual(receipt.runtime_inventory_digest,checked[1])
            self.assertEqual(service.receipt(uid,self.proof),receipt)
            with graph.transactions.transaction(read_only=True):
                guard = graph.owner_security.read()
                self.assertEqual((guard.mode,guard.authority_epoch),(SecurityMode.READY,2))
