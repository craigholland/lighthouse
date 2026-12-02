"""Exact request binding and proof lifecycle for a fresh Owner operation."""

from dataclasses import dataclass, field
from datetime import datetime
from hashlib import sha256
from uuid import UUID


@dataclass(frozen=True, slots=True)
class OwnerOperation:
    """Request fields bound to the verified operation, never a reserialized body."""

    uid: UUID
    method: str
    path: str
    body_digest: bytes = field(repr=False)

    @classmethod
    def from_request(cls, uid: UUID, method: str, path: str, body: bytes) -> "OwnerOperation":
        """Hash the exact bounded HTTP request bytes."""
        return cls(uid, method, path, sha256(body).digest())


@dataclass(frozen=True, slots=True)
class OwnerGrant:
    """A grant also serves as its dedicated, single-attempt WebAuthn challenge."""

    uid: UUID
    operation: OwnerOperation
    session_uid: UUID
    epoch: int
    challenge: bytes = field(repr=False)
    issued_at: datetime
    expires_at: datetime
    attempted_at: datetime | None = None
    verified_at: datetime | None = None
    claimed_at: datetime | None = None
    outcome: str | None = None

    def binds(self, operation: OwnerOperation, session_uid: UUID, epoch: int, now: datetime) -> bool:
        """Check exact request identity and fresh, current Owner authority."""
        return (
            operation == self.operation and session_uid == self.session_uid and epoch == self.epoch
            and self.issued_at <= now < self.expires_at
        )
