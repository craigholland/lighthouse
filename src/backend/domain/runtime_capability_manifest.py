"""Native, immutable capability publication identity without authority or execution."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class ManifestSubject(StrEnum):
    """Scope an approved declaration to its exact Agent or Runtime."""

    AGENT = "agent"
    RUNTIME = "runtime"


@dataclass(frozen=True, slots=True)
class CapabilityPublication:
    """Record revision identity and separately attributed Owner publication."""

    manifest_uid: UUID
    revision_uid: UUID
    ordinal: int
    document_digest: bytes
    owner_uid: UUID
    operation_uid: UUID
    epoch: int
    recorded_at: datetime


@dataclass(frozen=True, slots=True)
class CapabilityEvidenceReceipt:
    """Identify a committed result or withdrawal without returning the report."""

    uid: UUID
    revision_uid: UUID
    record_kind: str
    previous_uid: UUID | None
    owner_uid: UUID
    operation_uid: UUID
    accepting_epoch: int
    recorded_at: datetime
    outcome: str | None

@dataclass(frozen=True, slots=True)
class ObservedProposalClaim:
    """A bounded proposal with exact observed identity, not an attestation."""

    name: str
    kind: str
    source_kind: str
    version: str
    digest: str
    sample_uid: UUID

    @property
    def implementation_source(self) -> str:
        """Identify the versioned exact observed content with no invented source."""
        return f"sha256:{self.digest}"

    @property
    def description(self) -> str:
        """Describe only that the given proposal was observed."""
        return f"Observed {self.kind} proposal {self.name} ({self.version})."
