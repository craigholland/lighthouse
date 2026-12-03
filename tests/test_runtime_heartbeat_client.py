"""Exercise isolated heartbeat journal transitions with synthetic wire data only."""

from datetime import UTC, datetime, timedelta
import json
import unittest
from uuid import uuid4

from src.backend.domain.errors.runtime_client import (
    RuntimeClientProtocolError, RuntimeJournalHeldError, RuntimePresenceRateLimitedError,
    RuntimeTransportUnconfirmedError,
)
from src.backend.domain.runtime_client_attempt import (
    OriginalExecution, RuntimeAttemptPhase, RuntimeExecutionAttempt, RuntimeJournalBinding, RuntimeJournalState,
)
from src.backend.domain.runtime_session import RuntimeBinding, SessionMode
from src.backend.infrastructure.database.repositories.runtime_observations import merge_observation
from src.backend.services.contracts.runtime_client import RuntimeTransportResponse
from src.backend.services.models.runtime_presence import PresenceIssuanceInput, PresenceObservation
from src.backend.services.models.runtime_sessions import encode_256
from src.backend.services.runtime_heartbeat_client import RuntimeHeartbeatClient
from tests.test_runtime_client_sessions import ORIGIN, _Codec, _Journal


def sample(sequence: int) -> PresenceObservation:
    """Make bounded synthetic data with independently identified dimensions."""
    def dimension(value):
        return dict(sample_uid=uuid4(), sequence=sequence, age_ms=0, value=value, source="adapter_observed",
                    inference=None, diagnostic_code=None)
    return PresenceObservation(sample_uid=uuid4(), sequence=sequence, context_generation_uid=None,
        context_generation_source="unknown", observer_generation_uid=uuid4(), connector_health=dimension("healthy"),
        context_availability=dimension("available"), operational_state=dimension("awaiting_input"), adapter_version="test",
        environment_fingerprint="a"*64, manifest_revision_uid=None, capability_proposals=(), technical_reports=())


class _Wire:
    """Withhold each write outcome after recording what the exact typed client sent."""

    def __init__(self):
        self.issuance = []
        self.writes = 0
        self.ack = None
        self.now = datetime(2026, 12, 3, tzinfo=UTC)
        self.lose_issue = True
        self.issue_denials = []
        self.write_limited = False

    async def send(self, request, *, deadline):
        data = json.loads(request.body)
        if request.target.endswith("/challenges"):
            self.issuance.append(request.body)
            if self.issue_denials:
                return RuntimeTransportResponse(429, self.issue_denials.pop(0))
            if self.lose_issue:
                self.lose_issue = False
                raise RuntimeTransportUnconfirmedError("Synthetic challenge response loss")
            original = PresenceIssuanceInput.model_validate(data)
            received = data | dict(status="issued", request_fingerprint=original.fingerprint(), challenge_uid=str(uuid4()),
                                   nonce=encode_256(b"n"*32), issued_at=100, expires_at=159)
        elif request.target.endswith("/heartbeats"):
            self.writes += 1
            if self.write_limited:
                return RuntimeTransportResponse(429, b'{"code":"presence_rate_limited"}')
            original = PresenceIssuanceInput.model_validate(self._issuance(request))
            self.ack = original.model_dump(mode="json", exclude={"purpose", "execution_verifier", "expected_sequence",
                "proposed_sequence", "recovery_number", "recovery_uid"}) | {
                "sequence": original.proposed_sequence, "accepted_at": self.now.isoformat(),
                "current_lease_expires_at": (self.now+timedelta(seconds=60)).isoformat(),
                "request_fingerprint": original.fingerprint(), "participation_mode": "normal", "participation_version": 0,
            }
            raise RuntimeTransportUnconfirmedError("Synthetic accepted response loss")
        else:
            received = dict(outcome="accepted" if self.ack else "not_accepted",
                            closed_intent_number=data["intent_number"], receipt=self.ack)
        return RuntimeTransportResponse(200, json.dumps(received).encode())

    @staticmethod
    def _issuance(request):
        data = json.loads(request.body)
        return {key: value for key, value in data.items() if key not in ("challenge_uid", "observation")} | {
            "sample_uid": data["observation"]["sample_uid"],
        }


class RuntimeHeartbeatClientTests(unittest.IsolatedAsyncioTestCase):
    def fixture(self):
        """Bind the fake wire to one original confirmed synthetic execution."""
        scope = RuntimeJournalBinding(uuid4(), 1, "synthetic", RuntimeBinding(*(uuid4() for _ in range(5))), uuid4())
        attempt = RuntimeExecutionAttempt(uuid4(), SessionMode.CREATE, b"c"*32)
        original = OriginalExecution(uuid4(), attempt.uid, 1, 1, datetime(2026, 12, 2, 23, 59, 59, tzinfo=UTC),
                                     datetime(2026, 12, 3, 0, 0, 59, tzinfo=UTC))
        journal = _Journal(RuntimeJournalState(1, 1, scope, RuntimeAttemptPhase.SESSION_CONFIRMED,
            confirmed_execution=attempt, original=original, current_lease_expires_at=original.original_lease_expires_at))
        transport = _Wire()
        client = RuntimeHeartbeatClient(scope=scope, origin=ORIGIN, machine_fingerprint="d"*64,
                                        journal=journal, transport=transport, encoder=_Codec())
        return client, transport, original

    async def test_typed_rate_denials_keep_exact_intent_without_replay_or_lease_extension(self):
        client, transport, original = self.fixture()
        transport.lose_issue = False
        limited = b'{"code":"presence_rate_limited"}'
        transport.issue_denials = [limited]
        transport.write_limited = True

        with self.assertRaises(RuntimePresenceRateLimitedError):
            await client.pulse(sample(1), deadline=10)
        self.assertEqual(transport.writes, 0)
        with self.assertRaises(RuntimePresenceRateLimitedError):
            await client.pulse(sample(1), deadline=10)
        self.assertEqual(transport.issuance[0], transport.issuance[1])
        self.assertEqual(transport.writes, 1)
        with self.assertRaises(RuntimeJournalHeldError):
            await client.pulse(sample(1), deadline=10)

        transport.issue_denials = [limited]
        with self.assertRaises(RuntimePresenceRateLimitedError):
            await client.recover(deadline=10)
        state = await client.recover(deadline=10)
        self.assertEqual(transport.issuance[2], transport.issuance[3])
        self.assertEqual(transport.writes, 1)
        self.assertEqual((state.heartbeat_sequence,state.last_closed_intent_number), (0,1))
        self.assertIsNone(state.pending_heartbeat)
        self.assertEqual(state.original, original)
        self.assertEqual(state.current_lease_expires_at, original.original_lease_expires_at)

    async def test_unexpected_429_is_still_a_protocol_failure(self):
        client, transport, _ = self.fixture()
        transport.issue_denials = [b'{"code":"runtime_rate_limited"}']
        with self.assertRaises(RuntimeClientProtocolError):
            await client.pulse(sample(1), deadline=10)
        self.assertEqual(transport.writes, 0)

    async def test_same_unsigned_bytes_and_one_signed_mutation(self):
        client, transport, original = self.fixture()
        with self.assertRaises(RuntimeTransportUnconfirmedError):
            await client.pulse(sample(1), deadline=10)
        with self.assertRaises(RuntimeTransportUnconfirmedError):
            await client.pulse(sample(1), deadline=10)
        self.assertEqual(transport.issuance[0], transport.issuance[1])
        with self.assertRaises(RuntimeJournalHeldError):
            await client.pulse(None, deadline=10)
        recovered = await client.recover(deadline=10)
        self.assertEqual((recovered.heartbeat_sequence, recovered.last_closed_intent_number), (1, 1))
        self.assertEqual(transport.writes, 1)
        self.assertIsNone(recovered.pending_heartbeat)
        self.assertEqual(recovered.original, original)

    def test_repeated_dimensions_do_not_get_renewed_even_if_connectivity_changes(self):
        now = datetime(2026, 12, 3, tzinfo=UTC)
        first = sample(1)
        received, changed = merge_observation(None, first, now=now, lease=now+timedelta(seconds=60))
        self.assertTrue(changed)
        later = sample(2).model_copy(update={"observer_generation_uid": first.observer_generation_uid,
                                            "context_availability": first.context_availability,
                                            "operational_state": first.operational_state})
        next_result, changed = merge_observation(received, later, now=now+timedelta(seconds=25),
                                                  lease=now+timedelta(seconds=85))
        self.assertFalse(changed)
        self.assertEqual(next_result["operational_state"], received["operational_state"])
        self.assertGreater(next_result["connector_health"]["valid_until"], received["connector_health"]["valid_until"])
