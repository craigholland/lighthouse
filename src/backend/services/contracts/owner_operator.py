"""Application ports for protected operator operations and their authority."""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from src.backend.domain.owner_operator import OperatorEnrollment, OperatorOperation
from src.backend.domain.owner_security import ProtectedOwnerState


class OperatorControlReader(Protocol):
    """Expose private state only to the bounded operator workflow."""

    def read_protected(self) -> ProtectedOwnerState:
        """Return a fresh operator-protected snapshot outside all SQL transactions."""
        ...


class OperatorJournal(Protocol):
    """Use the caller-owned database transaction for the singleton operation."""

    def serialize(self) -> None:
        """Serialize operator preparations even when no installation row exists."""
        ...

    def read(self, uid: UUID) -> OperatorOperation | None:
        """Find only the specified durable operation."""
        ...

    def pending(self) -> OperatorOperation | None:
        """Find the unique unresolved action, without opening a new transaction."""
        ...

    def add(self, item: OperatorOperation) -> None:
        """Persist a new immutable admitted operation."""
        ...

    def enrollment(self, uid: UUID) -> OperatorEnrollment:
        """Load durable one-shot proof state for one known operation."""
        ...

    def issue_registration(self, uid: UUID, challenge: bytes, expires: datetime) -> None: ...

    def reserve_registration(self, uid: UUID, now: datetime) -> None: ...

    def save_candidate(self, uid: UUID, credential_id: bytes, key: bytes, counter: int,
                       assertion: bytes, expires: datetime) -> None: ...

    def reserve_assertion(self, uid: UUID, now: datetime) -> None: ...

    def commit(self, uid: UUID, recovery_uid: UUID, now: datetime) -> None: ...

    def abandon_expired(self, uid: UUID, now: datetime) -> None:
        """Retire only an exact uncommitted and expired operation."""
        ...
