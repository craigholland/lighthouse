"""Describe one protected Runtime execution and its uncertain local outcomes."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from src.backend.domain.runtime_enrollment import EnrollmentTarget
from src.backend.domain.runtime_presence import PresenceIntent
from src.backend.domain.runtime_session import RuntimeBinding, SessionMode, SessionProposal


class RuntimeAttemptPhase(StrEnum):
    """Distinguish pending proof, confirmed authority, and durable recovery holds."""

    ENROLLMENT_INCOMPLETE = "enrollment_incomplete"
    ENROLLMENT_UPLOAD_UNCERTAIN = "enrollment_upload_uncertain"
    ENROLLMENT_CANDIDATE = "enrollment_candidate"
    ENROLLMENT_PROOF_UNCERTAIN = "enrollment_proof_uncertain"
    ENROLLED = "enrolled"
    CREATE_PREPARED = "create_prepared"
    CREATE_UNCERTAIN = "create_uncertain"
    SESSION_CONFIRMED = "session_confirmed"
    REPLACEMENT_PREPARED = "replacement_prepared"
    REPLACEMENT_PROPOSAL_UNCERTAIN = "replacement_proposal_uncertain"
    REPLACEMENT_AWAITING_OWNER = "replacement_awaiting_owner"
    REPLACEMENT_UNCERTAIN = "replacement_uncertain"
    EXPIRED = "expired"
    REVOKED = "revoked"
    FAILED = "failed"


class HeartbeatAttemptPhase(StrEnum):
    """Keep an unresolved heartbeat distinct from an uncertain challenge issuance."""

    INTENT_PREPARED = "intent_prepared"
    ISSUANCE_UNCERTAIN = "issuance_uncertain"
    DESCRIPTOR_KNOWN = "descriptor_known"
    MUTATION_UNCERTAIN = "mutation_uncertain"
    RECOVERY_ISSUANCE_UNCERTAIN = "recovery_issuance_uncertain"


@dataclass(frozen=True, slots=True)
class RuntimeJournalBinding:
    """Bind local state to an exact public authority tuple without local references."""

    installation_uid: UUID
    authority_epoch: int
    audience: str
    binding: RuntimeBinding | EnrollmentTarget
    integration_uid: UUID | None
    runtime_key_fingerprint: str | None = None


@dataclass(frozen=True, slots=True)
class OriginalExecution:
    """Hold the originally committed Session identity and deadline without a secret."""

    session_uid: UUID
    operation_uid: UUID
    authority_epoch: int
    fence_counter: int
    created_at: datetime
    original_lease_expires_at: datetime


@dataclass(frozen=True, slots=True)
class RuntimeExecutionAttempt:
    """Retain the exact one-use operation and secret across an uncertain submission."""

    uid: UUID
    mode: SessionMode
    execution_secret: bytes = field(repr=False)
    proposal: SessionProposal | None = None

    def __post_init__(self) -> None:
        """Require real binary secret material, never a digest or lossy encoding."""
        if type(self.execution_secret) is not bytes or len(self.execution_secret) != 32:
            raise ValueError("Invalid Runtime execution secret")


@dataclass(frozen=True, slots=True)
class PresenceAttempt:
    """Freeze the exact observation and admitted identity until signed reconciliation."""

    intent: PresenceIntent
    phase: HeartbeatAttemptPhase
    expected_sequence: int
    observation_sample_uid: UUID
    issuance_fingerprint: str
    issuance_body: bytes = field(repr=False)
    observation_body: bytes = field(repr=False)
    challenge_uid: UUID | None = None
    nonce: str | None = field(default=None, repr=False)
    signature_issued_at: int | None = None
    signature_expires_at: int | None = None


@dataclass(frozen=True, slots=True)
class RuntimeJournalState:
    """Record one private attempt, its exact binding, and separately read current lease."""

    version: int
    revision: int
    binding: RuntimeJournalBinding
    phase: RuntimeAttemptPhase
    enrollment_operation_uid: UUID | None = None
    confirmed_execution: RuntimeExecutionAttempt | None = None
    pending_execution: RuntimeExecutionAttempt | None = None
    original: OriginalExecution | None = None
    current_lease_expires_at: datetime | None = None
    heartbeat_sequence: int = 0
    last_closed_intent_number: int = 0
    pending_heartbeat: PresenceAttempt | None = field(default=None, repr=False)
    enrollment_key_uid: UUID | None = None
