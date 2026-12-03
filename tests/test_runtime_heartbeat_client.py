"""Exercise isolated heartbeat journal transitions with synthetic wire data only."""

from datetime import UTC, datetime, timedelta
import json
import unittest
from unittest.mock import patch
from uuid import uuid4

from pydantic import ValidationError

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
from src.backend.services.models.runtime_journal import decode_journal, encode_journal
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
        self.signed_observation = None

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
            self.signed_observation = PresenceObservation.model_validate(data["observation"])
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
    def test_observation_allows_eight_combined_claims_but_rejects_nine(self):
        raw = sample(1).model_dump(mode="json")
        claim = {"kind":"integration", "source":"adapter", "version":"v1", "digest":"d"*64}
        raw["capability_proposals"] = [claim | {"name":f"claim{i}"} for i in range(4)]
        raw["technical_reports"] = [claim | {"name":f"report{i}", "outcome":"unsupported"} for i in range(4)]
        accepted = PresenceObservation.model_validate(raw)
        self.assertEqual(len(accepted.capability_proposals)+len(accepted.technical_reports), 8)
        raw["technical_reports"].append(claim | {"name":"ninth", "outcome":"inconclusive"})
        with self.assertRaises(ValidationError):
            PresenceObservation.model_validate(raw)

    def test_observation_accepts_exactly_four_kib_and_rejects_one_byte_more(self):
        raw = sample(1).model_dump(mode="json")
        for name in ("context_availability", "operational_state"):
            raw[name]["source"] = "adapter_inferred"
            raw[name]["inference"] = {"method":"m"*96, "version":"v"*96, "evidence_digest":"e"*64}
        raw["capability_proposals"] = [
            {"kind":"integration", "source":"adapter", "name":f"claim{i}", "version":"v1", "digest":"d"*64}
            for i in range(8)
        ]
        def size():
            return len(json.dumps(raw, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

        for claim in raw["capability_proposals"]:
            for field in ("name", "version"):
                claim[field] += "a" * min(96-len(claim[field]), max(0, 4096-size()))
        self.assertEqual(size(), 4096)
        accepted = PresenceObservation.model_validate(raw)
        self.assertEqual(len(accepted.model_dump_json().encode("utf-8")), 4096)
        expandable = next((claim, field) for claim in raw["capability_proposals"]
                          for field in ("name", "version") if len(claim[field]) < 96)
        expandable[0][expandable[1]] += "a"
        self.assertEqual(size(), 4097)
        with self.assertRaises(ValidationError):
            PresenceObservation.model_validate(raw)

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

    async def test_delayed_issuance_retry_keeps_frozen_ids_without_refreshing_old_facts(self):
        client, transport, _ = self.fixture()
        transport.lose_issue = False
        transport.issue_denials = [b'{"code":"presence_rate_limited"}']
        first = sample(1)
        with patch("src.backend.services.runtime_heartbeat_client.monotonic", return_value=0):
            with self.assertRaises(RuntimePresenceRateLimitedError):
                await client.pulse(first, deadline=5)
        transport.now += timedelta(seconds=45)
        with patch("src.backend.services.runtime_heartbeat_client.monotonic", return_value=45):
            with self.assertRaises(RuntimeTransportUnconfirmedError):
                await client.pulse(sample(1), deadline=50)
        self.assertEqual(transport.issuance[0], transport.issuance[1])
        issued = PresenceIssuanceInput.model_validate_json(transport.issuance[0])
        self.assertEqual(issued.sample_uid, first.sample_uid)
        sent = transport.signed_observation
        self.assertEqual(sent, first.with_elapsed_age(None))
        self.assertEqual(sent.context_availability.value, first.context_availability.value)
        projected, _ = merge_observation(None, sent, now=transport.now,
                                         lease=transport.now+timedelta(seconds=60))
        self.assertEqual(datetime.fromisoformat(projected["context_availability"]["valid_until"]), transport.now)
        settled = await client.recover(deadline=50)
        self.assertEqual(settled.heartbeat_sequence, 1)
        self.assertEqual(transport.writes, 1)
        self.assertIsNone(settled.pending_heartbeat)

    async def test_delayed_challenge_ack_and_signed_delivery_bound_independent_ages(self):
        client, transport, _ = self.fixture()
        transport.lose_issue = False
        issued_at = transport.now
        first = sample(1)
        first = first.model_copy(update={
            "context_availability": first.context_availability.model_copy(update={"age_ms": 8000}),
            "operational_state": first.operational_state.model_copy(update={"age_ms": 25000}),
        })
        send = transport.send

        async def delayed(request, *, deadline):
            if request.target.endswith("/heartbeats"):
                transport.now = issued_at + timedelta(seconds=12)
            return await send(request, deadline=deadline)

        with patch.object(transport, "send", side_effect=delayed), patch(
                "src.backend.services.runtime_heartbeat_client.monotonic", side_effect=[0,7]):
            with self.assertRaises(RuntimeTransportUnconfirmedError):
                await client.pulse(first, deadline=20)
        sent = transport.signed_observation
        self.assertEqual((sent.connector_health.age_ms, sent.context_availability.age_ms,
                          sent.operational_state.age_ms), (7000,15000,30000))
        accepted = transport.now
        projection, _ = merge_observation(None, sent, now=accepted, lease=accepted+timedelta(seconds=60),
                                           proof_elapsed=accepted-issued_at)
        self.assertEqual([datetime.fromisoformat(projection[name]["valid_until"]) - accepted
                          for name in ("connector_health", "context_availability", "operational_state")],
                         [timedelta(seconds=11), timedelta(seconds=3), timedelta(0)])
        # The receipt is reconciled later; it is not another acceptance or age anchor.
        transport.now += timedelta(seconds=40)
        recovered = await client.recover(deadline=60)
        self.assertEqual(recovered.current_lease_expires_at, accepted+timedelta(seconds=60))
        self.assertEqual(transport.writes, 1)

    async def test_reopened_pending_journal_cannot_refresh_an_observation_or_resend_it(self):
        client, transport, _ = self.fixture()
        first = sample(1)
        with self.assertRaises(RuntimeTransportUnconfirmedError):
            await client.pulse(first, deadline=5)
        pending = client._journal.state
        binding = pending.binding

        def reopen(state):
            journal = _Journal(decode_journal(encode_journal(state, binding), binding))
            return RuntimeHeartbeatClient(scope=binding, origin=ORIGIN, machine_fingerprint="d"*64,
                                          journal=journal, transport=transport, encoder=_Codec())

        reopened = reopen(pending)
        with self.assertRaises(RuntimeTransportUnconfirmedError):
            await reopened.pulse(sample(1), deadline=5)
        self.assertEqual(transport.issuance[0], transport.issuance[1])
        self.assertEqual(transport.signed_observation, first.with_elapsed_age(None))
        sent = reopened._journal.state
        self.assertEqual(sent.pending_heartbeat.observation_body, pending.pending_heartbeat.observation_body)
        signed_reopened = reopen(sent)
        with self.assertRaises(RuntimeJournalHeldError):
            await signed_reopened.pulse(None, deadline=5)
        recovered = await signed_reopened.recover(deadline=5)
        self.assertEqual(recovered.heartbeat_sequence, 1)
        self.assertEqual(transport.writes, 1)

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
