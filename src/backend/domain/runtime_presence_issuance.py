"""Model durable A1 descriptors and ephemeral proof cache without storage primitives."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class PresenceIssuanceStatus(StrEnum):
    """Differentiate issued proof from bounded public terminal metadata."""

    ISSUED = "issued"
    CONSUMED = "consumed"
    EXPIRED = "expired"
    CLOSED = "closed"


@dataclass(frozen=True, slots=True)
class PresenceIssuanceDetail:
    """Retain one identity and original times, never the cache nonce."""

    intent_number: int
    recovery_number: int | None
    fingerprint: str
    parent_fingerprint: str
    proof_uid: UUID | None
    issued_at: datetime | None
    expires_at: datetime | None
    status: PresenceIssuanceStatus | None


@dataclass(frozen=True, slots=True)
class PresenceIssuanceSlots:
    """Hold only fixed-size current, closed and recovery descriptors."""

    pending: PresenceIssuanceDetail | None
    closed: PresenceIssuanceDetail | None
    recovery: PresenceIssuanceDetail | None


@dataclass(frozen=True, slots=True)
class EphemeralPresenceProof:
    """Hold exact single-use public proof material separately from descriptive state."""

    uid: UUID
    presence_uid: UUID
    intent_number: int
    recovery_number: int | None
    fingerprint: str
    issued_at: datetime
    expires_at: datetime
    nonce_hash: bytes = field(repr=False)
    nonce: bytes = field(repr=False)
