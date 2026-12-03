"""Check native Pass 4 state and strict typed presence issuance with synthetic inputs."""

from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta
import unittest
from uuid import UUID, uuid4

from pydantic import ValidationError

from src.backend.domain.runtime_presence import (
    MAX_SEQUENCE,
    ConnectionState,
    ContextAvailability,
    OperationalState,
    PresenceIntent,
    observation_fresh_until,
    project_connection,
)
from src.backend.services.models.runtime_presence import PresenceIssuanceInput, SignedPresenceHeartbeat


def heartbeat_body() -> dict:
    """Provide deterministic public test identities and a synthetic hash."""
    keys = (
        "installation_uid", "runtime_uid", "authentication_key_uid", "machine_uid",
        "machine_certificate_uid", "association_uid", "integration_uid", "operation_uid",
        "session_uid", "sample_uid",
    )
    body = {key: f"00000000-0000-4000-8000-{i:012x}" for i, key in enumerate(keys, 1)}
    return {
        **body, "purpose": "heartbeat", "audience": "test.example",
        "authority_epoch": 2, "session_fence": {"authority_epoch": 2, "counter": 3},
        "intent_number": 1, "intent_uid": str(PresenceIntent(UUID(body["session_uid"]), 1).uid),
        "execution_verifier": "A" * 43, "expected_sequence": 0, "proposed_sequence": 1,
        "recovery_number": None, "recovery_uid": None,
    }


class RuntimePass4FoundationTests(unittest.TestCase):
    """Verify the foundation in isolation without claiming runtime readiness."""

    def test_identity_and_exact_fingerprint(self) -> None:
        body = heartbeat_body()
        claim = PresenceIssuanceInput.model_validate(body)
        self.assertEqual(str(claim.native_intent().uid), "8641ff08-186a-570c-a02d-9e50d6d36a99")
        self.assertEqual(claim.fingerprint(), "44e1452cb95634ea8089194847f1d334c135e82384cbd4d23aef1ae2caf49d5e")
        self.assertEqual(claim.fingerprint(parent=True), claim.fingerprint())
        with self.assertRaises(FrozenInstanceError):
            claim.native_intent().number = 2

    def test_recovery_has_exact_parent_and_separate_fingerprint(self) -> None:
        body = heartbeat_body()
        parent = PresenceIssuanceInput.model_validate(body)
        uid = PresenceIntent(parent.session_uid, parent.intent_number, 2).recovery_uid
        recovery = PresenceIssuanceInput.model_validate({
            **body, "purpose": "heartbeat_recovery", "recovery_number": 2, "recovery_uid": str(uid),
        })
        self.assertNotEqual(recovery.fingerprint(), parent.fingerprint())
        self.assertEqual(recovery.fingerprint(parent=True), parent.fingerprint())

    def test_reject_lossy_numbers_and_invalid_echoes(self) -> None:
        body = heartbeat_body()
        for overrides in (
            {"intent_number": True}, {"intent_number": 1.0}, {"intent_number": "1"},
            {"unknown": 0}, {"sample_uid": str(uuid4()).upper()},
            {"session_fence": {"authority_epoch": 1, "counter": 3}},
            {"intent_uid": str(uuid4())}, {"execution_verifier": "A" * 42 + "B"},
            {"proposed_sequence": 2}, {"expected_sequence": MAX_SEQUENCE},
            {"recovery_number": 1}, {"purpose": "heartbeat_recovery"},
        ):
            with self.subTest(overrides=overrides), self.assertRaises(ValidationError):
                PresenceIssuanceInput.model_validate({**body, **overrides})
        del body["recovery_uid"]
        with self.assertRaises(ValidationError):
            PresenceIssuanceInput.model_validate(body)


    def test_intent_recovery_and_sequence_limits_never_wrap_or_reuse_uuid_namespace(self):
        body = heartbeat_body()
        session = UUID(body["session_uid"])
        intent = PresenceIntent(session, MAX_SEQUENCE, MAX_SEQUENCE)
        terminal = body | {
            "intent_number": MAX_SEQUENCE, "intent_uid": str(intent.uid),
            "expected_sequence": MAX_SEQUENCE-1, "proposed_sequence": MAX_SEQUENCE,
            "purpose": "heartbeat_recovery", "recovery_number": MAX_SEQUENCE, "recovery_uid": str(intent.recovery_uid),
        }
        self.assertEqual(PresenceIssuanceInput.model_validate(terminal).native_intent(), intent)
        for field in ("intent_number", "recovery_number", "proposed_sequence"):
            with self.subTest(field=field), self.assertRaises(ValidationError):
                PresenceIssuanceInput.model_validate(terminal | {field: MAX_SEQUENCE+1})
        for field in ("runtime_uid", "session_uid", "sample_uid"):
            with self.subTest(field=field), self.assertRaises(ValidationError):
                PresenceIssuanceInput.model_validate(terminal | {field: str(intent.uid)})

    def test_signed_heartbeat_echo_has_one_envelope_sample_and_unknown_context(self):
        original = heartbeat_body()
        signed = dict(original)
        sample = signed.pop("sample_uid")
        def observation(value):
            return {"sample_uid": str(uuid4()), "sequence": 2, "age_ms": 0, "value": value,
                    "source": "adapter_observed", "inference": None, "diagnostic_code": None}
        signed["challenge_uid"] = str(uuid4())
        signed["observation"] = {
            "sample_uid": sample, "sequence": 1, "context_generation_uid": None,
            "context_generation_source": "unknown", "observer_generation_uid": str(uuid4()),
            "connector_health": observation("healthy"), "context_availability": observation("available"),
            "operational_state": observation("awaiting_input"), "adapter_version": "1.0",
            "environment_fingerprint": "d" * 64, "manifest_revision_uid": None,
            "capability_proposals": [], "technical_reports": [],
        }
        pulse = SignedPresenceHeartbeat.model_validate(signed)
        self.assertEqual(pulse.issuance().fingerprint(), PresenceIssuanceInput.model_validate(original).fingerprint())
        with self.assertRaises(ValidationError):
            SignedPresenceHeartbeat.model_validate(signed | {"sample_uid": sample})
        for bogus in ({"context_generation_uid": str(uuid4())}, {"connected": True},
                      {"context_generation_evidence": {"raw": "synthetic"}}):
            with self.subTest(bogus=bogus), self.assertRaises(ValidationError):
                SignedPresenceHeartbeat.model_validate(signed | {"observation": signed["observation"] | bogus})

    def test_authority_overrides_lease_and_exact_expiry_is_not_connected(self) -> None:
        now = datetime(2026, 12, 2, tzinfo=UTC)
        self.assertEqual(project_connection(
            authority_current=False, open_session=True, lease_expires_at=now + timedelta(seconds=1), now=now,
        ), ConnectionState.DISCONNECTED)
        self.assertEqual(project_connection(
            authority_current=True, open_session=True, lease_expires_at=now, now=now,
        ), ConnectionState.SESSION_EXPIRED)
        self.assertEqual(project_connection(
            authority_current=True, open_session=True, lease_expires_at=now + timedelta(microseconds=1), now=now,
        ), ConnectionState.CONNECTED)

    def test_observation_age_and_lease_are_independent_bounds(self) -> None:
        now = datetime(2026, 12, 2, tzinfo=UTC)
        self.assertEqual(observation_fresh_until(
            lease_expires_at=now + timedelta(seconds=60), accepted_at=now, reported_age=timedelta(seconds=12),
        ), now + timedelta(seconds=18))
        self.assertEqual(observation_fresh_until(
            lease_expires_at=now + timedelta(seconds=3), accepted_at=now, reported_age=timedelta(0),
        ), now + timedelta(seconds=3))
        self.assertEqual(observation_fresh_until(
            lease_expires_at=now + timedelta(seconds=3), accepted_at=now, reported_age=timedelta(seconds=40),
        ), now)
        self.assertEqual((ContextAvailability.AVAILABLE.value, OperationalState.AWAITING_INPUT.value),
                         ("available", "awaiting_input"))
