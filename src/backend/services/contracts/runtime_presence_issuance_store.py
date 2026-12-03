"""Consume narrow A1 issuance and proof-store methods inside the Registry lock."""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from src.backend.domain.runtime_presence import HeartbeatReceipt, RuntimeSessionPresence
from src.backend.domain.runtime_presence_issuance import EphemeralPresenceProof, PresenceIssuanceSlots


class RuntimePresenceIssuanceStore(Protocol):
    """Persist bounded replay metadata and charge windows in one caller-owned transaction."""

    def slots(self, presence_uid: UUID, *, lock: bool) -> PresenceIssuanceSlots | None:
        """Read fixed descriptor slots without retrieving any raw nonce."""
        ...

    def save_slots(self, presence_uid: UUID, value: PresenceIssuanceSlots) -> bool:
        """Replace the exact locked slots; false means the scoped record disappeared."""
        ...

    def proof(self, uid: UUID) -> EphemeralPresenceProof | None:
        """Read an immutable cache row under Registry serialization; it has no UPDATE grant."""
        ...

    def add_proof(self, proof: EphemeralPresenceProof) -> None:
        """Insert one proof with original nonce and exact input fingerprint."""
        ...

    def delete_proof(self, uid: UUID, presence_uid: UUID) -> bool:
        """Erase proof material on signed consumption, expiry, or invalidation."""
        ...

    def prune_expired(self, now: datetime) -> None:
        """Boundedly erase expired nonce material without deleting terminal descriptors."""
        ...

    def lock_charge_windows(self, certificate_uid: UUID) -> None:
        """Acquire existing rate-window rows before final proof-clock sampling."""
        ...

    def issue_charge(self, certificate_uid: UUID, now: datetime) -> None:
        """Charge both persistent rolling windows; caller rolls back on any failure."""
        ...

    def close_parent(
        self, current: RuntimeSessionPresence, intent_number: int, slots: PresenceIssuanceSlots, *,
        now: datetime, receipt: HeartbeatReceipt | None,
    ) -> bool:
        """Atomically advance the closed watermark, optionally apply one accepted lease, and redact proofs."""
        ...

    def accepted(self, presence_uid: UUID) -> HeartbeatReceipt | None:
        """Read the latest signed positive receipt without changing any authority."""
        ...

    def open_counts(self, runtime_uid: UUID, certificate_uid: UUID, now: datetime) -> tuple[int, int, int]:
        """Count presence globally and presence/legacy proofs for the shared exact pair."""
        ...
