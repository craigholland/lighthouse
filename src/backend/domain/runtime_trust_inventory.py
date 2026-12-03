"""Describe the public trust facts retained independently of a PostgreSQL backup."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from src.backend.domain.owner_security import DatabaseIdentity

INVENTORY_MAX_BYTES = 4 * 1024 * 1024
INVENTORY_MAX_ENTRIES = 16_384


class TrustKind(StrEnum):
    """Enumerate only public trust and lifecycle record categories."""

    RUNTIME_KEY = "runtime_key"
    MACHINE_CERTIFICATE = "machine_certificate"
    AGENT = "agent"
    RUNTIME = "runtime"
    MACHINE = "machine"
    ASSOCIATION = "association"
    RETIRED_KEY = "retired_key"
    RETIRED_CERTIFICATE = "retired_certificate"
    RETIRED_MACHINE_KEY = "retired_machine_key"
    RETIRED_ISSUER_SERIAL = "retired_issuer_serial"


@dataclass(frozen=True, slots=True)
class TrustEntry:
    """Retain identity/closed state or a public fingerprint, never secret material."""

    kind: TrustKind
    uid: UUID
    state: str
    fingerprint: str | None = None
    epoch: int | None = None
    runtime_uid: UUID | None = None
    machine_uid: UUID | None = None
    leaf_key_fingerprint: str | None = None
    issuer_serial_digest: str | None = None



@dataclass(frozen=True, slots=True)
class ParticipationCapture:
    """Retain current Owner participation and its version, never execution state."""

    runtime_uid: UUID
    mode: str
    version: int
    operation_uid: UUID | None
    changed_at: datetime | None
    recovery_uid: UUID | None = None


@dataclass(frozen=True, slots=True)
class ManifestCapture:
    """Keep public identity and known publication high-water, not the declaration."""

    uid: UUID
    agent_uid: UUID
    runtime_uid: UUID | None
    revision_uid: UUID
    revision_digest: str
    high_water: int


@dataclass(frozen=True, slots=True)
class VerificationCapture:
    """Keep exactly a latest chain identity and digest, without report content."""

    uid: UUID
    revision_uid: UUID
    criterion_digest: str
    scope_digest: str
    result_digest: str


@dataclass(frozen=True, slots=True)
class Pass4TrustCapture:
    """Bound the complete public recovery summary independently of a backup."""

    modes: tuple[ParticipationCapture, ...] = ()
    manifest_heads: tuple[ManifestCapture, ...] = ()
    verification_heads: tuple[VerificationCapture, ...] = ()

    @property
    def size(self) -> int:
        """Count every summary against the common inventory limit."""
        return len(self.modes) + len(self.manifest_heads) + len(self.verification_heads)


@dataclass(frozen=True, slots=True)
class RuntimeTrustInventory:
    """Bind a complete export to a captured source and an exact protected operation."""

    installation_uid: UUID
    owner_uid: UUID
    source_database: DatabaseIdentity
    source_epoch: int
    operation_uid: UUID
    restore_intent_uid: UUID | None
    recovery_operation_uid: UUID | None
    captured_at: datetime
    entries: tuple[TrustEntry, ...]
    allowlist: tuple[str, ...]
    pass4: Pass4TrustCapture = Pass4TrustCapture()


@dataclass(frozen=True, slots=True)
class RuntimeRecoveryReceipt:
    """Attest to the protected export and count honestly unavailable historical rows."""

    operation_uid: UUID
    inventory_digest: str
    authority_epoch: int
    recovered_at: datetime
    missing_records: int
