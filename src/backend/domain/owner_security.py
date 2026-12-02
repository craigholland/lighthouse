"""Native installation security values for the single Lighthouse Owner."""

from dataclasses import dataclass
from enum import StrEnum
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
