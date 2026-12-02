"""Define one durable Runtime credential transition and its immutable source observation."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class TransitionKind(StrEnum):
    """Use the same two-phase handoff for all approved changes."""

    ROTATE = "rotate"
    MIGRATE = "migrate"
    FORCE_MIGRATE = "force_migrate"


class TransitionState(StrEnum):
    """Preparation and proof never grant operational authority."""

    PREPARED = "prepared"
    PROVEN = "proven"
    ACTIVATED = "activated"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


class SourceKeyState(StrEnum):
    """An explicitly observed current or historical key, never a candidate."""

    ACTIVE = "active"
    REVOKED = "revoked"


@dataclass(frozen=True, slots=True)
class TransitionSource:
    """Pin exact source identities, with explicit state or no current slot."""

    key_uid: UUID | None
    key_state: SourceKeyState | None
    association_uid: UUID | None
    association_open: bool | None


@dataclass(frozen=True, slots=True)
class RuntimeKeyTransition:
    """Own the destination plan, candidate proof and terminal association receipt."""

    uid: UUID
    runtime_uid: UUID
    source: TransitionSource
    machine_uid: UUID
    machine_certificate_uid: UUID
    authority_epoch: int
    kind: TransitionKind
    reason: str
    created_at: datetime
    expires_at: datetime
    state: TransitionState = TransitionState.PREPARED
    candidate_key_uid: UUID | None = None
    proven_at: datetime | None = None
    finished_at: datetime | None = None
    result_association_uid: UUID | None = None
