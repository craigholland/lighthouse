"""Verify Node sequencing/authority with synthetic ports, not live Runtime proof."""

from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
import unittest
from uuid import UUID

from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.registry import NodeUnavailableError
from src.backend.domain.errors.runtime_participation import RuntimeAccessDeniedError
from src.backend.domain.node_status import NodeAvailability
from src.backend.domain.registry import AgentRuntime, Node, RuntimeLifecycle
from src.backend.domain.runtime_credential import RuntimeCredential
from src.backend.domain.runtime_participation import ConnectionState, NodeConfiguration, RuntimeAuthority
from src.backend.services.lighthouse_node.availability_service import NodeAvailabilityService
from src.backend.services.lighthouse_node.process_state import NodeProcessState
from src.backend.services.lighthouse_node.runtime_participation_service import RuntimeParticipationService
from src.backend.services.models.runtime_participation import RuntimeAuthentication


class RuntimeParticipationTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 5, tzinfo=UTC)
        self.in_scope = False
        self.pg_down = False
        self.redis_down = False
        self.external_calls = 0
        self.node = Node(UUID(int=1), UUID(int=2))
        self.mode = NodeAvailability.ENABLED
        self.credential = RuntimeCredential(UUID(int=3), UUID(int=4), b"synthetic-public-key", self.now)
        self.runtime = AgentRuntime(UUID(int=4), UUID(int=5), self.node.uid, "Codex A", "codex", credential_ref=self.credential.uid)
        self.proof = None

        @contextmanager
        def transaction(*, read_only=False):
            self.assertFalse(self.in_scope)
            self.in_scope = True
            try:
                if self.pg_down:
                    raise PersistenceError()
                yield
            finally:
                self.in_scope = False

        def configuration():
            self.assertTrue(self.in_scope)
            return NodeConfiguration(self.node, self.mode)

        def authority(uid):
            self.assertTrue(self.in_scope)
            return RuntimeAuthority(self.runtime, self.credential) if uid == self.runtime.uid else None

        def record(evidence):
            self.assertTrue(self.in_scope)
            self.proof = evidence
            return True

        self.repository = SimpleNamespace(get_configuration=configuration, get_authority=authority,
                                          record_possession=record, get_possession=lambda uid, key: self.proof)
        self.transactions = SimpleNamespace(transaction=transaction)
        outer = self

        class Presence:
            def __init__(self):
                self.challenges = {}
                self.sessions = {}
                self.current = {}

            def external(self):
                outer.assertFalse(outer.in_scope)
                outer.external_calls += 1
                if outer.redis_down:
                    raise NodeUnavailableError("synthetic Redis outage")

            def check_ready(self):
                self.external()

            def reset(self):
                self.external()
                self.challenges.clear()
                self.sessions.clear()
                self.current.clear()

            def put_challenge(self, challenge):
                self.external()
                self.challenges[challenge.uid] = challenge

            def take_challenge(self, uid):
                self.external()
                return self.challenges.pop(uid, None)

            def replace_session(self, session):
                self.external()
                self.current[session.runtime_uid] = session.token
                self.sessions[session.token] = session

            def get_session(self, token):
                self.external()
                session = self.sessions.get(token)
                return session if session and self.current.get(session.runtime_uid) == token and session.valid_at(outer.now) else None

            def renew_session(self, token, expires):
                session = self.get_session(token)
                if session:
                    session = replace(session, expires_datetime=expires)
                    self.sessions[token] = session
                return session

            def mark_disconnecting(self, token):
                session = self.get_session(token)
                if session:
                    session = replace(session, connection_state=ConnectionState.DISCONNECTING)
                    self.sessions[token] = session
                return session

            def remove_session(self, token):
                self.external()
                session = self.sessions.pop(token, None)
                if session and self.current.get(session.runtime_uid) == token:
                    self.current.pop(session.runtime_uid)

            def clear_runtime(self, uid):
                self.external()
                if token := self.current.pop(uid, None):
                    self.sessions.pop(token, None)
                self.challenges = {key: value for key, value in self.challenges.items() if value.runtime_uid != uid}

        def verify(public_key, payload, signature):
            self.assertFalse(self.in_scope)
            return public_key == b"synthetic-public-key" and payload.startswith(b"lighthouse.runtime-auth.v1\0") and signature == b"synthetic-signature"

        self.presence = Presence()
        self.process = NodeProcessState()
        self.process.interfaces_ready = True
        self.availability = NodeAvailabilityService(self.repository, self.transactions, self.presence, self.process)
        self.availability.reconcile()
        self.service = RuntimeParticipationService(self.node.uid, self.repository, self.transactions,
                                                  self.presence, SimpleNamespace(verify=verify),
                                                  self.availability, clock=lambda: self.now)

    def authenticate(self):
        challenge = self.service.begin_authentication(self.runtime.uid)
        request = RuntimeAuthentication(runtime_uid=self.runtime.uid, challenge_uid=challenge.uid, signature=b"synthetic-signature")
        return self.service.authenticate(request), request

    def test_one_use_proof_and_one_current_session_without_new_runtime_identity(self):
        first, request = self.authenticate()
        with self.assertRaises(RuntimeAccessDeniedError):
            self.service.authenticate(request)
        second, _ = self.authenticate()
        with self.assertRaises(RuntimeAccessDeniedError):
            self.service.get_access(first.token.get_secret_value())
        access = self.service.get_access(second.token.get_secret_value())
        self.assertEqual(access.runtime_uid, self.runtime.uid)
        self.assertEqual(self.proof.credential_uid, self.credential.uid)

    def test_heartbeat_renews_then_expiration_requires_authentication(self):
        session, _ = self.authenticate()
        token = session.token.get_secret_value()
        self.assertEqual(session.heartbeat_interval_seconds, 15)
        self.now += timedelta(seconds=15)
        renewed = self.service.heartbeat(token)
        self.assertEqual(renewed.expires_datetime, self.now + timedelta(seconds=60))
        self.now += timedelta(seconds=60)
        with self.assertRaises(RuntimeAccessDeniedError):
            self.service.heartbeat(token)

    def test_invalid_or_expired_proof_never_establishes_possession(self):
        challenge = self.service.begin_authentication(self.runtime.uid)
        invalid = RuntimeAuthentication(runtime_uid=self.runtime.uid, challenge_uid=challenge.uid, signature=b"wrong-signature")
        with self.assertRaises(RuntimeAccessDeniedError):
            self.service.authenticate(invalid)
        challenge = self.service.begin_authentication(self.runtime.uid)
        self.now += timedelta(seconds=60)
        expired = RuntimeAuthentication(runtime_uid=self.runtime.uid, challenge_uid=challenge.uid, signature=b"synthetic-signature")
        with self.assertRaises(RuntimeAccessDeniedError):
            self.service.authenticate(expired)
        self.assertIsNone(self.proof)

    def test_postgresql_outage_stops_every_runtime_operation_before_redis(self):
        session, request = self.authenticate()
        token = session.token.get_secret_value()
        self.pg_down = True
        before = self.external_calls
        operations = [lambda: self.service.begin_authentication(self.runtime.uid), lambda: self.service.authenticate(request),
                      lambda: self.service.get_access(token), lambda: self.service.heartbeat(token), lambda: self.service.disconnect(token)]
        for operation in operations:
            with self.assertRaises(NodeUnavailableError):
                operation()
        self.assertEqual(self.external_calls, before)
        self.assertIsNone(self.availability.get_status().desired_mode)
        self.pg_down = False
        self.assertFalse(self.availability.get_status().ready)
        self.assertIn(token, self.presence.sessions)  # A status query does not reset it.
        self.assertTrue(self.availability.reconcile().ready)
        with self.assertRaises(RuntimeAccessDeniedError):
            self.service.get_access(token)

    def test_suspended_mode_preserves_existing_heartbeat_and_disconnect_deadline(self):
        session, _ = self.authenticate()
        token = session.token.get_secret_value()
        self.mode = NodeAvailability.SUSPENDED
        self.assertTrue(self.availability.get_status().ready)
        with self.assertRaises(RuntimeAccessDeniedError):
            self.service.begin_authentication(self.runtime.uid)
        heartbeat = self.service.heartbeat(token)
        disconnect = self.service.disconnect(token)
        self.assertIs(disconnect.connection_state, ConnectionState.DISCONNECTING)
        self.assertEqual(disconnect.expires_datetime, heartbeat.expires_datetime)

    def test_current_administrative_authority_rejects_stale_redis_tokens(self):
        session, _ = self.authenticate()
        token = session.token.get_secret_value()
        self.runtime = replace(self.runtime, lifecycle=RuntimeLifecycle.SUSPENDED)
        with self.assertRaises(RuntimeAccessDeniedError):
            self.service.get_access(token)
        self.runtime = replace(self.runtime, lifecycle=RuntimeLifecycle.ENABLED, credential_ref=UUID(int=99))
        with self.assertRaises(RuntimeAccessDeniedError):
            self.service.heartbeat(token)

    def test_readiness_requires_listeners_and_redis_and_preserves_stored_mode(self):
        self.process.interfaces_ready = False
        self.assertFalse(self.availability.get_status().ready)
        self.process.interfaces_ready = True
        self.redis_down = True
        self.assertFalse(self.availability.get_status().ready)
        self.redis_down = False
        self.mode = NodeAvailability.SUSPENDED
        status = NodeAvailabilityService(self.repository, self.transactions, self.presence, NodeProcessState()).get_status()
        self.assertIs(status.desired_mode, NodeAvailability.SUSPENDED)
        self.assertFalse(status.ready)
