"""Describe a durable Session proposal and its one-use, operation-bound proof."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from src.backend.domain.runtime_session import RuntimeBinding, RuntimeFence, SessionMode, SessionProposal


class RuntimeProofPurpose(StrEnum):
    """Sign distinct challenge purposes so a proof cannot authorize another use."""

    SESSION_CREATE = "session_create"
    SESSION_REPLACEMENT_PROPOSAL = "session_replacement_proposal"
    SESSION_REPLACE = "session_replace"
    SESSION_INSPECT = "session_inspect"
    OPERATION_RECOVERY = "operation_recovery"
    ENROLLMENT_COMPLETE = "enrollment_complete"
    TRANSITION_PROOF = "transition_proof"


class RuntimeOperationOutcome(StrEnum):
    """Only durable terminal outcomes can end an uncertain operation."""

    COMMITTED = "committed"
    STALE = "stale"
    EXPIRED = "expired"
    REVOKED = "revoked"


@dataclass(frozen=True, slots=True)
class ActiveRuntimeAuthority:
    """Current locked registration evidence, with public cryptographic material only."""

    binding: RuntimeBinding
    fence: RuntimeFence
    machine_fingerprint: str
    public_spki: bytes
    certificate_not_before: datetime
    certificate_not_after: datetime
    integration_uid: UUID | None = None


@dataclass(frozen=True, slots=True)
class RuntimeChallenge:
    """A bounded public proof challenge; its stored verifier cannot act as a nonce."""

    uid: UUID
    operation_uid: UUID
    binding: RuntimeBinding
    authority_epoch: int
    purpose: RuntimeProofPurpose
    nonce_verifier: bytes | None = field(repr=False)
    issued_at: datetime
    expires_at: datetime
    consumed_at: datetime | None = None
    invalidated_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class SessionOperation:
    """Immutable Session intent, proof/approval evidence and eventual result identity."""

    uid: UUID
    binding: RuntimeBinding
    mode: SessionMode
    execution_verifier: bytes | None = field(repr=False)
    created_at: datetime
    proposal_expires_at: datetime
    recovery_expires_at: datetime
    proposal: SessionProposal
    original_challenge_uid: UUID | None = None
    verified_at: datetime | None = None
    approved_owner_session_uid: UUID | None = None
    approved_owner_grant_uid: UUID | None = None
    approval_expires_at: datetime | None = None
    outcome: RuntimeOperationOutcome | None = None
    resolved_at: datetime | None = None
    result_session_uid: UUID | None = None
    integration_uid: UUID | None = None
