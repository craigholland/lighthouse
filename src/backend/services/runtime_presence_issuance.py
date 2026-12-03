"""Issue exact idempotent A1 descriptors without claiming or renewing Session authority."""

from dataclasses import replace
from datetime import datetime, timedelta
from hashlib import sha256
from hmac import compare_digest
from secrets import token_bytes
from uuid import uuid4

from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.runtime_presence import RuntimePresenceConflictError, RuntimePresenceDetailExpiredError
from src.backend.domain.errors.runtime_proof import RuntimeProofError
from src.backend.domain.runtime_presence import RuntimeSessionPresence
from src.backend.domain.runtime_presence_admission import require_presence_slot
from src.backend.domain.runtime_presence_issuance import (
    EphemeralPresenceProof, PresenceIssuanceDetail, PresenceIssuanceSlots, PresenceIssuanceStatus,
)
from src.backend.services.contracts.owner_control import OwnerControlReader
from src.backend.services.contracts.owner_security_repository import OwnerSecurityStore
from src.backend.services.contracts.registry_repository import RegistryRepository
from src.backend.services.contracts.runtime_presence_issuance_store import RuntimePresenceIssuanceStore
from src.backend.services.contracts.runtime_presence_store import RuntimePresenceStore
from src.backend.services.contracts.runtime_session_store import RuntimeSessionStore
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.models.runtime_presence import PresenceChallengeView, PresenceIssuanceInput
from src.backend.services.models.runtime_sessions import decode_256, encode_256
from src.backend.services.owner_admission import require_ready_installation


class RuntimePresenceIssuance:
    """Bind new and recovered proof allocation to one exact, currently eligible Session."""

    def __init__(
        self, *, sessions: RuntimeSessionStore, presence: RuntimePresenceStore,
        store: RuntimePresenceIssuanceStore, registry: RegistryRepository, security: OwnerSecurityStore,
        control: OwnerControlReader, transactions: TransactionManager,
    ) -> None:
        """Inject only the existing request scope and its consuming repository contracts."""
        self._sessions, self._presence, self._store, self._registry = sessions, presence, store, registry
        self._security, self._control, self._transactions = security, control, transactions

    def issue(self, request: PresenceIssuanceInput, machine_fingerprint: str) -> PresenceChallengeView:
        """Commit one original descriptor and charge, or return an exact retained status.

        The shared Registry lock serializes new proofs against legacy issuance,
        lifecycle and signed settlement. Fresh PG time is read after current
        authority and slot locks. Cache rows are immutable under this scope. Rejected or duplicate requests do not
        consume charge budget or extend any proof, fence or lease.
        """
        data = PresenceIssuanceInput.model_validate(request)
        control = self._control.read_ready()
        with self._transactions.transaction():
            require_ready_installation(control, self._security.read(lock_for_admission=True))
            self._registry.serialize()
            authority = self._sessions.authority(data.native_binding(), lock=True)
            slot = self._sessions.active_slot(data.runtime_uid)
            current = self._presence.current(data.session_uid, lock=True, include_verifier=True)
            if (authority is None or slot is None or current is None or slot.terminated_at is not None
                    or control.installation_uid != data.installation_uid
                    or control.authority_epoch != data.authority_epoch
                    or data.audience != f"urn:lighthouse:installation:{control.installation_uid}:runtime:v1"
                    or not compare_digest(authority.machine_fingerprint, machine_fingerprint)
                    or data.integration_uid != authority.integration_uid
                    or not data.integration_uid == current.integration_uid == slot.integration_uid
                    or slot.uid != data.session_uid or slot.operation_uid != data.operation_uid
                    or current.runtime_uid != data.runtime_uid
                    or not data.session_fence.native_fence() == current.fence == slot.fence == authority.fence
                    or current.execution_verifier is None
                    or not compare_digest(current.execution_verifier, decode_256(data.execution_verifier))):
                raise RuntimeProofError("Current Runtime presence authority required")
            slots = self._store.slots(current.uid, lock=True)
            if slots is None:
                raise PersistenceError()
            proofs = {
                item.proof_uid: self._store.proof(item.proof_uid)
                for item in (slots.pending, slots.recovery) if item is not None and item.proof_uid is not None
            }
            now = self._sessions.now()
            if (not authority.certificate_not_before <= now < authority.certificate_not_after
                    or now >= current.current_lease_expires_at):
                raise RuntimeProofError("Current Runtime presence authority required")
            parent = data.fingerprint(parent=True)
            if data.purpose == "heartbeat":
                existing = self._parent(slots, current, data)
                if existing is not None:
                    self._check_hash(existing.fingerprint, parent)
                    if existing.status is not None:
                        return self._replay(data, current, existing, proofs.get(existing.proof_uid), now, slots)
                if data.expected_sequence != current.sequence:
                    raise RuntimePresenceConflictError()
            else:
                slots, replay = self._recovery(slots, current, data, proofs, now, parent)
                if replay is not None:
                    return replay
            return self._allocate(data, current, slots, now, authority.certificate_not_after)

    @staticmethod
    def _check_hash(have: str, expected: str) -> None:
        """Deny a different request under a retained transient number."""
        if not compare_digest(have, expected):
            raise RuntimePresenceConflictError()

    @staticmethod
    def _parent(
        slots: PresenceIssuanceSlots, current: RuntimeSessionPresence, data: PresenceIssuanceInput,
    ) -> PresenceIssuanceDetail | None:
        """Resolve retained parent identity before evaluating new traffic budgets."""
        if data.intent_number <= current.closed_intent_number:
            if slots.closed is None or slots.closed.intent_number != data.intent_number:
                raise RuntimePresenceDetailExpiredError()
            return slots.closed
        if data.intent_number != current.closed_intent_number + 1:
            raise RuntimePresenceConflictError()
        if slots.pending is not None and slots.pending.intent_number != data.intent_number:
            raise PersistenceError()
        return slots.pending

    def _recovery(
        self, slots: PresenceIssuanceSlots, current: RuntimeSessionPresence, data: PresenceIssuanceInput,
        proofs: dict, now: datetime, parent: str,
    ) -> tuple[PresenceIssuanceSlots, PresenceChallengeView | None]:
        """Reuse only one retained recovery attempt; never displace a still-live proof."""
        known = self._parent(slots, current, data)
        if known is not None:
            self._check_hash(known.fingerprint, parent)
        elif data.expected_sequence != current.sequence:
            raise RuntimePresenceConflictError()
        previous = slots.recovery
        prior_number = 0
        if previous is not None:
            cached = proofs.get(previous.proof_uid)
            live = (previous.status is PresenceIssuanceStatus.ISSUED and previous.expires_at is not None
                    and previous.expires_at > now)
            if previous.intent_number == data.intent_number:
                prior_number = previous.recovery_number
                if data.recovery_number == prior_number:
                    self._check_hash(previous.fingerprint, data.fingerprint())
                    return slots, self._replay(data, current, previous, cached, now, slots)
                if data.recovery_number < prior_number:
                    raise RuntimePresenceDetailExpiredError()
            if live:
                raise RuntimePresenceConflictError()
        if data.recovery_number != prior_number + 1:
            raise RuntimePresenceConflictError()
        if known is None:
            slots = replace(slots, pending=PresenceIssuanceDetail(
                data.intent_number, None, parent, parent, None, None, None, None,
            ))
        return slots, None

    def _replay(
        self, data: PresenceIssuanceInput, current: RuntimeSessionPresence, detail: PresenceIssuanceDetail,
        proof: EphemeralPresenceProof | None, now: datetime, slots: PresenceIssuanceSlots,
    ) -> PresenceChallengeView:
        """Return exactly the original descriptor or a nonce-free terminal status."""
        status = detail.status
        if status is PresenceIssuanceStatus.ISSUED and detail.expires_at is not None and detail.expires_at <= now:
            if detail.proof_uid is not None:
                self._store.delete_proof(detail.proof_uid, current.uid)
            terminal = replace(detail, status=PresenceIssuanceStatus.EXPIRED)
            slots = replace(slots, pending=terminal) if data.purpose == "heartbeat" else replace(slots, recovery=terminal)
            if not self._store.save_slots(current.uid, slots):
                raise PersistenceError()
            return self._view(data, terminal)
        if status is PresenceIssuanceStatus.ISSUED:
            if (proof is None or proof.uid != detail.proof_uid or proof.presence_uid != current.uid
                    or proof.intent_number != detail.intent_number or proof.recovery_number != detail.recovery_number
                    or proof.fingerprint != detail.fingerprint or proof.issued_at != detail.issued_at
                    or proof.expires_at != detail.expires_at or not compare_digest(sha256(proof.nonce).digest(), proof.nonce_hash)):
                raise PersistenceError()
            return self._view(data, detail, proof.nonce)
        return self._view(data, detail)

    def _allocate(
        self, data: PresenceIssuanceInput, current: RuntimeSessionPresence, slots: PresenceIssuanceSlots,
        now: datetime, certificate_end: datetime,
    ) -> PresenceChallengeView:
        """Create one proof and its two durable charges inside the caller's transaction."""
        self._store.lock_charge_windows(data.machine_certificate_uid)
        final_now = self._sessions.now()
        if final_now < now:
            raise RuntimeProofError("Presence issuance clock regressed")
        now = final_now
        deadline = min(now + timedelta(seconds=60), current.current_lease_expires_at, certificate_end)
        if int(deadline.timestamp()) <= int(now.timestamp()):
            raise RuntimeProofError("Presence challenge has no usable validity")
        self._store.prune_expired(now)
        total, pair, legacy_pair = self._store.open_counts(data.runtime_uid, data.machine_certificate_uid, now)
        require_presence_slot(presence_open=total, presence_pair=pair, legacy_pair=legacy_pair)
        self._store.issue_charge(data.machine_certificate_uid, now)
        nonce, fingerprint, proof_uid = token_bytes(32), data.fingerprint(), uuid4()
        proof = EphemeralPresenceProof(
            proof_uid, current.uid, data.intent_number, data.recovery_number, fingerprint, now, deadline,
            sha256(nonce).digest(), nonce,
        )
        detail = PresenceIssuanceDetail(data.intent_number, data.recovery_number, fingerprint, data.fingerprint(parent=True),
                                        proof_uid, now, deadline, PresenceIssuanceStatus.ISSUED)
        self._store.add_proof(proof)
        slots = replace(slots, pending=detail) if data.purpose == "heartbeat" else replace(slots, recovery=detail)
        if not self._store.save_slots(current.uid, slots):
            raise PersistenceError()
        return self._view(data, detail, nonce)

    @staticmethod
    def _view(
        data: PresenceIssuanceInput, detail: PresenceIssuanceDetail, nonce: bytes | None = None,
    ) -> PresenceChallengeView:
        """Echo full exact validated data, without a heartbeat receipt or new authority."""
        if detail.status is None:
            raise PersistenceError()
        return PresenceChallengeView(
            **data.model_dump(), status=detail.status, request_fingerprint=detail.fingerprint,
            challenge_uid=detail.proof_uid, nonce=None if nonce is None else encode_256(nonce),
            issued_at=None if detail.issued_at is None else int(detail.issued_at.timestamp()),
            expires_at=None if detail.expires_at is None else int(detail.expires_at.timestamp()),
        )
