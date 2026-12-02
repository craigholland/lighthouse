"""Application transaction port for a fresh Owner operation."""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from src.backend.domain.owner_grant import OwnerGrant


class OwnerGrantStore(Protocol):
    """Persist approval and outcomes in the caller's existing SQL scope."""

    def get_by_operation(self, operation_uid: UUID) -> OwnerGrant | None:
        """Read immutable binding and its current one-way proof state."""
        ...

    def count_issued(self, session_uid: UUID, since: datetime) -> int:
        """Count recent issuance to bound outstanding authenticator work."""
        ...

    def issue(self, grant: OwnerGrant) -> None:
        """Insert a new independent operation challenge."""
        ...

    def reserve(self, uid: UUID, now: datetime) -> None:
        """Reserve the one verification attempt."""
        ...

    def verify(self, uid: UUID, now: datetime) -> None:
        """Record completed fresh user verification."""
        ...

    def claim(self, uid: UUID, now: datetime) -> None:
        """Atomically consume the grant for its bound operation."""
        ...

    def complete(self, uid: UUID, outcome: str) -> None:
        """Record a terminal outcome once; do not change operation authority."""
        ...
