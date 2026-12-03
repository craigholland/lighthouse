"""Represent an execution proposal and the server's durable Session result."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID


@dataclass(frozen=True, slots=True)
class RuntimeFence:
    """Fence authority by protected Owner epoch and Runtime-local counter."""

    authority_epoch: int
    counter: int


@dataclass(frozen=True, slots=True)
class RuntimeBinding:
    """Name all public identities whose exact current relationship authorizes use."""

    runtime_uid: UUID
    authentication_key_uid: UUID
    machine_uid: UUID
    machine_certificate_uid: UUID
    # Session input requires a UID; a destination candidate may have no source interval.
    association_uid: UUID | None


@dataclass(frozen=True, slots=True)
class SessionProposal:
    """Immutable slot observation and proposed Session identity, not a lease.

    The observed lease is signed context. The current lease is evaluated
    separately after lock acquisition; it is not a version field.
    """

    expected_session_uid: UUID | None
    expected_session_lease_expires_at: datetime | None
    expected_fence: RuntimeFence
    proposed_session_uid: UUID
    proposed_fence: RuntimeFence


class SessionMode(StrEnum):
    """Distinguish ordinary creation from explicitly approved replacement."""

    CREATE = "create"
    REPLACE = "replace"


@dataclass(frozen=True, slots=True)
class RuntimeSession:
    """One confirmed execution lease; no Runtime presence or Owner authority."""

    uid: UUID
    operation_uid: UUID
    binding: RuntimeBinding
    fence: RuntimeFence
    execution_verifier: bytes | None = field(repr=False)
    created_at: datetime
    lease_expires_at: datetime
    terminated_at: datetime | None = None
    integration_uid: UUID | None = None
    current_lease_expires_at: datetime | None = None
    current_execution_verifier: bytes | None = field(default=None, repr=False)
    heartbeat_sequence: int = 0
    closed_intent_number: int = 0

    @property
    def effective_lease_expires_at(self) -> datetime:
        """Use a verified current projection without replacing the original receipt deadline."""
        return self.current_lease_expires_at or self.lease_expires_at
