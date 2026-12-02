"""Native Owner session lifecycle; bearer material is excluded."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

OWNER_SESSION_ABSOLUTE = timedelta(hours=8)
OWNER_SESSION_IDLE = timedelta(minutes=15)


@dataclass(frozen=True, slots=True)
class OwnerSession:
    """The persisted clock and authority state of an Owner session."""

    uid: UUID
    owner_uid: UUID
    authority_epoch: int
    created_at: datetime
    last_activity_at: datetime
    revoked_at: datetime | None = None

    def is_current(self, now: datetime, *, owner_uid: UUID, authority_epoch: int) -> bool:
        """Check this Session at fresh database time, without extending it."""
        return (
            self.revoked_at is None
            and self.owner_uid == owner_uid
            and self.authority_epoch == authority_epoch
            and self.created_at <= self.last_activity_at <= now
            and now < self.created_at + OWNER_SESSION_ABSOLUTE
            and now < self.last_activity_at + OWNER_SESSION_IDLE
        )
