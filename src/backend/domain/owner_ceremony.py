"""Native verified authenticator and bounded login ceremony state."""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True, slots=True)
class OwnerAuthenticator:
    """Immutable key snapshot; proof acceptance also checks the live stored counter."""

    uid: UUID
    owner_uid: UUID
    credential_id: bytes = field(repr=False)
    public_key: bytes = field(repr=False)
    sign_count: int


@dataclass(frozen=True, slots=True)
class OwnerLoginChallenge:
    """Issued challenge bound to an Owner, epoch and database expiration."""

    uid: UUID
    owner_uid: UUID
    authority_epoch: int
    challenge: bytes = field(repr=False)
    issued_at: datetime
    expires_at: datetime
    consumed_at: datetime | None = None
    attempted_at: datetime | None = None

    def is_current(self, now: datetime, owner_uid: UUID, epoch: int) -> bool:
        """Check ownership, epoch, replay state and exact expiration."""
        return (
            self.owner_uid == owner_uid and self.authority_epoch == epoch
            and self.consumed_at is None and self.issued_at <= now < self.expires_at
        )
