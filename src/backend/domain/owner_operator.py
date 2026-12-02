"""Durable metadata for one privately authorized Owner operator action."""

from dataclasses import dataclass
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
