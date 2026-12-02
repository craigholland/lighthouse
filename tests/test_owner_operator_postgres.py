"""Exercise the protected journal with the actual disposable PostgreSQL role."""

import os
import unittest
from dataclasses import replace
from datetime import timedelta
from hashlib import sha256
from types import SimpleNamespace
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError

from src.backend.domain.errors.owner_security import OwnerAuthorizationError, OwnerHeldOperationError
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.owner_security import OperatorCapability, ProtectedOwnerState, SecurityMode
from src.backend.infrastructure.database.sqlalchemy.session import Database
from src.backend.services.owner_operator import OwnerOperator
from tests.postgres_fixtures import PostgresTestCase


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
            "UPDATE public.owner_operator_operations SET committed_at=issued_at",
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
