"""Settle one signed heartbeat or recovery under current, serialized authority."""

from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from hashlib import sha256
from hmac import compare_digest

from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.runtime_presence import RuntimePresenceConflictError, RuntimePresenceDetailExpiredError
from src.backend.domain.errors.runtime_proof import RuntimeProofError
from src.backend.domain.runtime_presence import HeartbeatReceipt, RuntimeSessionPresence, SESSION_LEASE
from src.backend.domain.runtime_presence_issuance import (
    EphemeralPresenceProof, PresenceIssuanceDetail, PresenceIssuanceSlots, PresenceIssuanceStatus,
)
from src.backend.domain.runtime_proof import VerifiedRuntimeProof
from src.backend.services.contracts.owner_control import OwnerControlReader
from src.backend.services.contracts.owner_security_repository import OwnerSecurityStore
from src.backend.services.contracts.registry_repository import RegistryRepository
from src.backend.services.contracts.runtime_presence_issuance_store import RuntimePresenceIssuanceStore
from src.backend.services.contracts.runtime_presence_settlement import PresenceObservationSink
from src.backend.services.contracts.runtime_presence_store import RuntimePresenceStore
from src.backend.services.contracts.runtime_session_store import RuntimeSessionStore
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.models.runtime_presence import PresenceIssuanceInput, SignedPresenceHeartbeat, SignedPresenceRecovery
from src.backend.services.models.runtime_sessions import decode_256
from src.backend.services.owner_admission import require_ready_installation


class PresenceRecoveryOutcome(StrEnum):
    """Report only exact signed reconciliation results; none renews a lease."""

    ACCEPTED = "accepted"
    NOT_ACCEPTED = "not_accepted"
    SUPERSEDED = "superseded_receipt_unavailable"


@dataclass(frozen=True, slots=True)
class PresenceRecoveryDecision:
    """Retain the prior result as-is, or a durable nonacceptance without success."""

    outcome: PresenceRecoveryOutcome
    closed_intent_number: int
    receipt: HeartbeatReceipt | None


class RuntimePresenceSettlement:
    """Validate and settle only an exact currently useful and previously signed proof."""

    def __init__(
        self, *, sessions: RuntimeSessionStore, presence: RuntimePresenceStore,
        store: RuntimePresenceIssuanceStore, observations: PresenceObservationSink, registry: RegistryRepository,
        security: OwnerSecurityStore, control: OwnerControlReader, transactions: TransactionManager,
    ) -> None:
        """Inject current per-request authority and explicitly owned observation persistence."""
        self._sessions, self._presence, self._store = sessions, presence, store
        self._observations, self._registry = observations, registry
        self._security, self._control, self._transactions = security, control, transactions

    def public_key(self, data: PresenceIssuanceInput, machine_fingerprint: str) -> bytes:
        """Read only candidate public proof material, ending SQL before RFC verification."""
        control = self._control.read_ready()
        with self._transactions.transaction(read_only=True):
            require_ready_installation(control, self._security.read())
            graph = self._sessions.authority(data.native_binding(), lock=False)
            if (graph is None or graph.machine_fingerprint != machine_fingerprint
                    or graph.integration_uid != data.integration_uid or graph.fence != data.session_fence.native_fence()
                    or control.installation_uid != data.installation_uid or control.authority_epoch != data.authority_epoch
                    or data.audience != f"urn:lighthouse:installation:{control.installation_uid}:runtime:v1"
                    or not graph.certificate_not_before <= self._sessions.now() < graph.certificate_not_after):
                raise RuntimeProofError("Current presence proof authority required")
            return graph.public_spki

    def settle(
        self, request: SignedPresenceHeartbeat | SignedPresenceRecovery, proof: VerifiedRuntimeProof, *, verified_spki: bytes,
    ) -> HeartbeatReceipt | PresenceRecoveryDecision:
        """Recheck exact current authority, consume one proof, and settle without widening the fence."""
        data = request.issuance()
        control = self._control.read_ready()
        with self._transactions.transaction():
            require_ready_installation(control, self._security.read(lock_for_admission=True))
            self._registry.serialize()
            graph = self._sessions.authority(data.native_binding(), lock=True)
            slot = self._sessions.active_slot(data.runtime_uid)
            current = self._presence.current(data.session_uid, lock=True, include_verifier=True)
            if (graph is None or slot is None or current is None or slot.terminated_at is not None
                    or control.installation_uid != data.installation_uid or control.authority_epoch != data.authority_epoch
                    or data.audience != f"urn:lighthouse:installation:{control.installation_uid}:runtime:v1"
                    or graph.machine_fingerprint != proof.machine_fingerprint or graph.public_spki != verified_spki
                    or graph.integration_uid != data.integration_uid
                    or not data.integration_uid == slot.integration_uid == current.integration_uid
                    or slot.uid != data.session_uid or slot.operation_uid != data.operation_uid
                    or current.runtime_uid != data.runtime_uid or slot.binding != data.native_binding()
                    or not data.session_fence.native_fence() == graph.fence == slot.fence == current.fence
                    or current.execution_verifier is None or proof.execution_verifier is None
                    or not compare_digest(current.execution_verifier, proof.execution_verifier)
                    or not compare_digest(current.execution_verifier, decode_256(data.execution_verifier))
                    or proof.runtime_uid != data.runtime_uid or proof.key_id != str(data.authentication_key_uid)):
                raise RuntimeProofError("Current presence proof authority required")
            slots = self._store.slots(current.uid, lock=True)
            cached = self._store.proof(request.challenge_uid)
            now = self._sessions.now()
            if (slots is None or cached is None or now >= current.current_lease_expires_at
                    or not graph.certificate_not_before <= now < graph.certificate_not_after):
                raise RuntimeProofError("Current presence proof authority required")
            detail = slots.pending if data.purpose == "heartbeat" else slots.recovery
            self._proof_matches(detail, data, current, cached, proof, now)
            if isinstance(request, SignedPresenceHeartbeat):
                return self._renew(request, data, current, slots, now, cached.issued_at)
            return self._recover(data, current, slots, now)

    @staticmethod
    def _proof_matches(
        detail: PresenceIssuanceDetail | None, data: PresenceIssuanceInput,
        current: RuntimeSessionPresence, cached: EphemeralPresenceProof, proof: VerifiedRuntimeProof, now: datetime,
    ) -> None:
        """Require this exact Session's live fingerprint, nonce, and original signature times."""
        if (detail is None or detail.status is not PresenceIssuanceStatus.ISSUED
                or detail.proof_uid != cached.uid or cached.presence_uid != current.uid
                or detail.intent_number != data.intent_number or detail.recovery_number != data.recovery_number
                or detail.fingerprint != cached.fingerprint or detail.fingerprint != data.fingerprint()
                or cached.intent_number != data.intent_number or cached.recovery_number != data.recovery_number
                or detail.issued_at != cached.issued_at or detail.expires_at != cached.expires_at
                or not cached.issued_at <= now < cached.expires_at or now.timestamp() >= proof.expires
                or (proof.created, proof.expires) != (int(cached.issued_at.timestamp()), int(cached.expires_at.timestamp()))
                or not compare_digest(cached.nonce_hash, sha256(decode_256(proof.nonce)).digest())):
            raise RuntimeProofError("Exact live presence proof required")

    def _renew(
        self, request: SignedPresenceHeartbeat, data: PresenceIssuanceInput, current: RuntimeSessionPresence,
        slots: PresenceIssuanceSlots, now: datetime, proof_issued_at: datetime,
    ) -> HeartbeatReceipt:
        """Commit one consecutive accepted heartbeat and its observation/mode snapshot."""
        if (data.intent_number != current.closed_intent_number + 1 or data.expected_sequence != current.sequence
                or request.observation.sequence != data.proposed_sequence or slots.pending is None):
            raise RuntimePresenceConflictError()
        expires = now + SESSION_LEASE
        participation = self._observations.record(
            data, request.observation, accepted_at=now, lease_expires_at=expires,
            proof_elapsed=now - proof_issued_at,
        )
        receipt = HeartbeatReceipt(
            data.native_intent().uid, data.intent_number, data.proposed_sequence, data.sample_uid, now, expires,
            data.fingerprint(), participation.mode, participation.version,
        )
        recovery = slots.recovery
        if recovery is not None and recovery.intent_number == data.intent_number:
            recovery = replace(recovery, status=PresenceIssuanceStatus.CLOSED)
        closed = PresenceIssuanceSlots(None, replace(slots.pending, status=PresenceIssuanceStatus.CONSUMED), recovery)
        if not self._store.close_parent(current, data.intent_number, closed, now=now, receipt=receipt):
            raise RuntimePresenceConflictError()
        return receipt

    def _recover(
        self, data: PresenceIssuanceInput, current: RuntimeSessionPresence, slots: PresenceIssuanceSlots, now: datetime,
    ) -> PresenceRecoveryDecision:
        """Return an original outcome or close unaccepted work with no renewal."""
        if slots.recovery is None:
            raise PersistenceError()
        used = replace(slots.recovery, status=PresenceIssuanceStatus.CONSUMED)
        detail = slots.closed if data.intent_number <= current.closed_intent_number else slots.pending
        if detail is None or detail.intent_number != data.intent_number:
            raise RuntimePresenceDetailExpiredError()
        if not compare_digest(detail.fingerprint, data.fingerprint(parent=True)):
            raise RuntimePresenceConflictError()
        if data.intent_number == current.closed_intent_number + 1:
            closed = PresenceIssuanceSlots(None, replace(detail, status=PresenceIssuanceStatus.CLOSED), used)
            if data.expected_sequence != current.sequence or not self._store.close_parent(
                current, data.intent_number, closed, now=now, receipt=None,
            ):
                raise RuntimePresenceConflictError()
            return PresenceRecoveryDecision(PresenceRecoveryOutcome.NOT_ACCEPTED, data.intent_number, None)
        if data.intent_number != current.closed_intent_number or used.proof_uid is None:
            raise RuntimePresenceDetailExpiredError()
        if not self._store.delete_proof(used.proof_uid, current.uid) or not self._store.save_slots(
            current.uid, replace(slots, recovery=used),
        ):
            raise RuntimePresenceConflictError()
        receipt = self._store.accepted(current.uid)
        if (receipt is not None and receipt.intent_number == data.intent_number
                and compare_digest(receipt.request_fingerprint, data.fingerprint(parent=True))):
            return PresenceRecoveryDecision(PresenceRecoveryOutcome.ACCEPTED, current.closed_intent_number, receipt)
        outcome = (PresenceRecoveryOutcome.NOT_ACCEPTED if detail.status is PresenceIssuanceStatus.CLOSED
                   else PresenceRecoveryOutcome.SUPERSEDED)
        return PresenceRecoveryDecision(outcome, current.closed_intent_number, None)
