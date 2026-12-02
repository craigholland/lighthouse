"""Native installation security values for the single Lighthouse Owner."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from hashlib import sha256
from hmac import compare_digest
from uuid import UUID


class SecurityMode(StrEnum):
    """Durable admission state shared by the database and operator record."""

    UNINITIALIZED = "uninitialized"
    BOOTSTRAP_PENDING = "bootstrap_pending"
    SECURITY_PENDING = "security_pending"
    RECOVERY_REQUIRED = "recovery_required"
    RECOVERY_PENDING = "recovery_pending"
    READY = "ready"


@dataclass(frozen=True, slots=True)
class DatabaseIdentity:
    """PostgreSQL control identifier and database OID, not credentials."""

    system_identifier: int
    database_oid: int


@dataclass(frozen=True, slots=True)
class InstallationSecurity:
    """Durable security state read in the caller's database transaction."""

    installation_uid: UUID
    owner_uid: UUID
    authority_epoch: int
    mode: SecurityMode
    database: DatabaseIdentity


@dataclass(frozen=True, slots=True)
class ReadyOwnerControl:
    """Public-to-the-backend subset of a validated ready operator record."""

    installation_uid: UUID
    owner_uid: UUID
    authority_epoch: int
    database: DatabaseIdentity


@dataclass(frozen=True, slots=True)
class OperatorCapability:
    """Bounded proof-of-possession authority for one pending operator operation."""

    verifier: bytes = field(repr=False)
    expires_at: datetime

    def permits(self, presented: bytes, now: datetime) -> bool:
        """Check proof against the protected verifier using authoritative database time."""
        remaining = (self.expires_at - now).total_seconds()
        return (
            0 < remaining <= 900 and len(presented) == 32
            and compare_digest(self.verifier, sha256(presented).digest())
        )


@dataclass(frozen=True, slots=True)
class ProtectedOwnerState:
    """Private operator transition envelope. Never serialize through public status."""

    installation_uid: UUID
    owner_uid: UUID
    authority_epoch: int
    database: DatabaseIdentity
    mode: SecurityMode
    recovery_code_uid: UUID | None
    recovery_code_verifier: bytes | None = field(repr=False)
    pending_operation_uid: UUID | None
    pending_authority_epoch: int | None
    capability: OperatorCapability | None = field(repr=False)
    restore_intent_uid: UUID | None = None
