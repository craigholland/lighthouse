"""Durable metadata for one privately authorized Owner operator action."""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from src.backend.domain.owner_security import DatabaseIdentity, OperatorCapability, SecurityMode


@dataclass(frozen=True, slots=True)
class OperatorBinding:
    """The authorized operation and scope without any credential material."""

    operation_uid: UUID
    installation_uid: UUID
    owner_uid: UUID
    prior_epoch: int
    next_epoch: int
    database: DatabaseIdentity
    mode: SecurityMode


@dataclass(frozen=True, slots=True)
class OperatorOperation:
    """A durable, fixed pending binding and its terminal verification time."""

    binding: OperatorBinding
    capability: OperatorCapability
    issued_at: datetime
    committed_at: datetime | None = None
    abandoned_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class OperatorEnrollment:
    """A durable snapshot of the one-shot proofs and the verified candidate."""

    registration_challenge: bytes | None = field(repr=False)
    registration_expires: datetime | None
    registration_attempted: datetime | None
    candidate_id: bytes | None = field(repr=False)
    candidate_key: bytes | None = field(repr=False)
    candidate_count: int | None
    assertion_challenge: bytes | None = field(repr=False)
    assertion_expires: datetime | None
    assertion_attempted: datetime | None
    recovery_code_uid: UUID | None


@dataclass(frozen=True, slots=True)
class OperatorReceipt:
    """Committed metadata sufficient to compare the final protected ready record."""

    binding: OperatorBinding
    recovery_code_uid: UUID
    committed_at: datetime
    runtime_inventory_digest: str | None = None
