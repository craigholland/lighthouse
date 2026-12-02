"""Application port for Owner login challenges and enrolled public keys."""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from src.backend.domain.owner_ceremony import OwnerAuthenticator, OwnerLoginChallenge


class OwnerCeremonyStore(Protocol):
    """Operate within a caller-owned transaction and installation guard."""

    def active_credentials(self, owner_uid: UUID) -> tuple[bytes, ...]:
        """Return the bounded collection of currently enrolled credential IDs."""
        ...

    def credential(self, owner_uid: UUID, credential_id: bytes) -> OwnerAuthenticator | None:
        """Read the active key and counter for this exact enrolled credential."""
        ...

    def count_issued(self, owner_uid: UUID, since: datetime) -> int:
        """Count challenges issued in the current rate window."""
        ...

    def issue(self, challenge: OwnerLoginChallenge) -> None:
        """Persist a newly generated challenge."""
        ...

    def challenge(self, uid: UUID) -> OwnerLoginChallenge | None:
        """Read a specific challenge including its explicit consumption state."""
        ...

    def reserve_attempt(self, uid: UUID, now: datetime) -> None:
        """Reserve the one permitted verification attempt before cryptographic work."""
        ...

    def consume(self, uid: UUID, now: datetime) -> None:
        """Record one-time use or reject if this challenge is already consumed."""
        ...

    def advance_counter(self, credential: OwnerAuthenticator, new_count: int) -> None:
        """Revalidate the verified active key snapshot and advance its counter."""
        ...

    def install_verified(self, credential: OwnerAuthenticator, now: datetime) -> None:
        """Retire prior credentials/challenges and store one verified authenticator."""
        ...
