"""Application-owned Owner session storage port."""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from src.backend.domain.owner_session import OwnerSession


class OwnerSessionStore(Protocol):
    """Access sessions only inside the caller's existing transaction."""

    def now(self) -> datetime:
        """Return fresh UTC database time, not the transaction start time."""
        ...

    def by_verifier(self, verifier: bytes, *, lock: bool = False) -> OwnerSession | None:
        """Find the Session associated with the digest, optionally locking it."""
        ...

    def by_uid(self, uid: UUID, *, lock: bool = False) -> OwnerSession | None:
        """Read the exact approving Session without credential verifiers or idle extension."""
        ...

    def replace(self, session: OwnerSession, verifier: bytes) -> None:
        """Revoke prior sessions and insert the new one under an exclusive guard."""
        ...

    def touch(self, uid: UUID, now: datetime) -> None:
        """Advance only the explicitly validated, locked Session's idle clock."""
        ...

    def revoke(self, uid: UUID, now: datetime) -> None:
        """Revoke a Session without removing its identifying history."""
        ...

    def revoke_owner(self, owner_uid: UUID, now: datetime) -> None:
        """Retire every current session when authority changes."""
        ...
