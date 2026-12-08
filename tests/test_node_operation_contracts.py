"""Exercise small operation/observation contracts; fakes do not prove Redis/SQL."""

from contextlib import contextmanager
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
import unittest

from src.backend.domain.administration import OwnerAuthority
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.runtime_participation import ObservationUnavailableError, RuntimeAccessDeniedError
from src.backend.domain.node_status import NodeAvailability
from src.backend.domain.runtime_observation import (
    OperationalState, ObservationSource, RuntimeObservationSnapshot,
)
from src.backend.domain.runtime_participation import ConnectionState
from src.backend.services.models.runtime_participation import RuntimeObservationReport
import tests.test_runtime_participation as fixtures


class NodeOperationContracts(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.RuntimeParticipationTests()
        self.f.setUp()
        f = self.f
        self.owner = OwnerAuthority()
        self.audits = []
        self.audit_fails = False
        configuration = f.repository.get_configuration
        f.repository.get_configuration = lambda **kwargs: configuration()

        @contextmanager
        def transaction(*, read_only=False):
            self.assertFalse(f.in_scope)
            mode, audits = f.mode, self.audits[:]
            f.in_scope = True
            try:
                if f.pg_down:
                    raise PersistenceError()
                yield
            except Exception:
                f.mode, self.audits[:] = mode, audits
                raise
            finally:
                f.in_scope = False

        def save_mode(uid, mode):
            self.assertTrue(f.in_scope)
            self.assertEqual(uid, f.node.uid)
            f.mode = mode

        def audit(value):
            self.assertTrue(f.in_scope)
            if self.audit_fails:
                raise RuntimeError("synthetic audit failure")
            self.audits.append(value)

        f.repository.save_mode = save_mode
        f.transactions.transaction = transaction
        f.availability._audit = SimpleNamespace(append=audit)
        f.availability._clock = lambda: f.now
        f.service._authentication_guard = f.process.authentication_lock
        self.latest = {}
        self.observation_down = False

        def put(token, observation):
            self.assertFalse(f.in_scope)
            if self.observation_down:
                raise ObservationUnavailableError()
            session = f.presence.get_session(token)
            if session is None or session.runtime_uid != observation.runtime_uid:
                return False
            prior = self.latest.get(observation.runtime_uid)
            if prior and prior[0] == token and observation.observed_datetime <= prior[1].observed_datetime:
                return True
            self.latest[observation.runtime_uid] = token, observation
            return True

        def snapshot(uid, credential_uid):
            self.assertFalse(f.in_scope)
            if self.observation_down:
                raise ObservationUnavailableError()
            stored = self.latest.get(uid)
            token = f.presence.current.get(uid)
            session = f.presence.get_session(token) if token else None
            eligible = session is not None and session.credential_uid == credential_uid
            return RuntimeObservationSnapshot(stored[1] if stored else None,
                session.connection_state if eligible else ConnectionState.DISCONNECTED,
                bool(eligible and stored and stored[0] == token))

        f.presence.put_observation = put
        f.presence.observation_snapshot = snapshot

    def view(self):
        return self.f.service.observations((self.f.runtime.uid,), owner=self.owner)[0]

    def report(self, state, token):
        return self.f.service.report_observation(RuntimeObservationReport(
            state=state, source=ObservationSource.HOST_OBSERVED), token=token)

    def test_node_pause_preserves_session_and_audit_failure_rolls_back_intent(self):
        f = self.f
        session, _ = f.authenticate()
        token = session.token.get_secret_value()
        suspended = f.availability.set_mode(NodeAvailability.SUSPENDED, owner=self.owner)
        self.assertTrue(suspended.ready)
        self.assertEqual(suspended.desired_mode, NodeAvailability.SUSPENDED)
        self.assertEqual(f.service.heartbeat(token).runtime_uid, f.runtime.uid)
        with self.assertRaises(RuntimeAccessDeniedError):
            f.service.begin_authentication(f.runtime.uid)
        f.availability.set_mode(NodeAvailability.SUSPENDED, owner=self.owner)
        self.assertEqual(len(self.audits), 1)
        self.audit_fails = True
        with self.assertRaisesRegex(RuntimeError, 'synthetic audit failure'):
            f.availability.set_mode(NodeAvailability.ENABLED, owner=self.owner)
        self.assertEqual(f.mode, NodeAvailability.SUSPENDED)
        self.assertEqual(len(self.audits), 1)
        self.audit_fails = False
        f.availability.set_mode(NodeAvailability.ENABLED, owner=self.owner)
        self.assertEqual(f.service.get_access(token).runtime_uid, f.runtime.uid)
        self.assertEqual(f.presence.current[f.runtime.uid], token)
        self.assertEqual(len(self.audits), 2)

    def test_owner_grpc_projects_mode_and_preserves_observation_absence(self):
        """Exercise both Owner handlers through the generated protected requests."""
        from lighthouse.common.v1 import node_pb2 as common
        from lighthouse.node.administration.v1 import administration_pb2 as wire
        from src.backend.services.lighthouse_node.grpc_api import _BackendRPC

        f = self.f
        session, _ = f.authenticate()
        self.report(OperationalState.BUSY, session.token.get_secret_value())
        workers = SimpleNamespace(runtime_call=lambda call: call(f.service),
                                  availability_call=lambda call: call(f.availability))
        endpoint = _BackendRPC(workers, b"synthetic")
        ctx = SimpleNamespace(invocation_metadata=lambda: [("authorization", "Bearer synthetic")])
        request = wire.GetObservationsRequest(runtime_uids=[str(f.runtime.uid)])
        snapshot = endpoint.GetObservations(request, ctx).runtimes[0]
        self.assertEqual(snapshot.observation.state, common.OPERATIONAL_STATE_BUSY)
        self.assertTrue(snapshot.observation.HasField("observed_datetime"))
        self.observation_down = True
        failed = endpoint.GetObservations(request, ctx).runtimes[0]
        self.assertEqual(failed.operational_state, common.OPERATIONAL_STATE_UNKNOWN)
        self.assertFalse(failed.HasField("observation"))
        self.assertFalse(failed.HasField("connection_state"))
        result = endpoint.SetMode(wire.SetModeRequest(desired_mode=wire.NODE_AVAILABILITY_SUSPENDED), ctx)
        self.assertEqual(result.status.desired_mode, wire.NODE_AVAILABILITY_SUSPENDED)

    def test_old_session_cannot_overwrite_new_evidence_or_make_new_session_busy(self):
        f = self.f
        old, _ = f.authenticate()
        old_token = old.token.get_secret_value()
        previous = self.report(OperationalState.BUSY, old_token)
        new, _ = f.authenticate()
        new_token = new.token.get_secret_value()
        view = self.view()
        self.assertEqual((view.operational_state, view.connection_state), (OperationalState.UNKNOWN, ConnectionState.CONNECTED))
        self.assertTrue(view.stale)
        self.assertEqual(view.observation, previous)
        self.report(OperationalState.IDLE, new_token)
        # Simulate replacement after access resolution but before the atomic write.
        original = f.service.get_access
        f.service.get_access = lambda token: original(new_token)
        with self.assertRaises(RuntimeAccessDeniedError):
            self.report(OperationalState.BUSY, old_token)
        f.service.get_access = original
        self.assertEqual(self.view().operational_state, OperationalState.IDLE)

    def test_older_overlapping_same_session_report_cannot_replace_newer_idle(self):
        f = self.f
        session, _ = f.authenticate()
        token = session.token.get_secret_value()
        original_put = f.presence.put_observation

        def delayed_put(supplied, older):
            f.presence.put_observation = original_put
            f.now += timedelta(microseconds=1)
            self.report(OperationalState.IDLE, token)
            return original_put(supplied, older)

        f.presence.put_observation = delayed_put
        acknowledged = self.report(OperationalState.BUSY, token)
        latest = self.view()
        self.assertEqual(latest.operational_state, OperationalState.IDLE)
        self.assertGreater(latest.observation.observed_datetime, acknowledged.observed_datetime)
        self.report(OperationalState.BUSY, token)  # Equal timestamp keeps established IDLE.
        self.assertEqual(self.view().observation, latest.observation)

    def test_stale_or_failed_observation_does_not_break_heartbeat_or_claim_current_busy(self):
        f = self.f
        session, _ = f.authenticate()
        token = session.token.get_secret_value()
        observation = self.report(OperationalState.BUSY, token)
        for _ in range(5):
            f.now += timedelta(seconds=15)
            f.service.heartbeat(token)
        stale = self.view()
        self.assertEqual(stale.operational_state, OperationalState.UNKNOWN)
        self.assertEqual(stale.observation, observation)
        self.assertTrue(stale.stale)
        self.report(OperationalState.BUSY, token)
        self.assertEqual(self.view().operational_state, OperationalState.BUSY)
        self.observation_down = True
        with self.assertRaises(ObservationUnavailableError):
            self.report(OperationalState.IDLE, token)
        failed = self.view()
        self.assertEqual(failed.operational_state, OperationalState.UNKNOWN)
        self.assertIsNone(failed.connection_state)
        self.assertIsNone(failed.observation)
        self.assertEqual(f.service.heartbeat(token).runtime_uid, f.runtime.uid)
        self.assertFalse(f.process.reconciliation_required)

    def test_ineligible_runtime_cannot_appear_connected_from_old_redis_state(self):
        f = self.f
        session, _ = f.authenticate()
        self.report(OperationalState.BUSY, session.token.get_secret_value())
        f.credential = replace(f.credential, revoked_datetime=f.now)
        view = self.view()
        self.assertEqual(view.connection_state, ConnectionState.DISCONNECTED)
        self.assertEqual(view.operational_state, OperationalState.UNKNOWN)
        self.assertIsNotNone(view.observation)
        self.assertTrue(view.stale)


if __name__ == '__main__':
    unittest.main()
