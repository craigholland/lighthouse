"""Describe bounded public Owner evidence, never credential or execution material."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from src.backend.domain.runtime_session import SessionProposal


@dataclass(frozen=True, slots=True)
class AuthorizationEvidence:
    """Show the original public binding and one-way consumption/revocation facts."""

    uid: UUID
    machine_uid: UUID
    machine_certificate_uid: UUID
    association_uid: UUID | None
    transition_uid: UUID | None
    purpose: str
    authority_epoch: int
    issued_at: datetime
    expires_at: datetime
    consumed_at: datetime | None
    revoked_at: datetime | None


@dataclass(frozen=True, slots=True)
class KeyEvidence:
    """Expose public identity and algorithm without any key bytes."""

    uid: UUID
    fingerprint: str
    algorithm: str
    authority_epoch: int
    state: str
    created_at: datetime
    proven_at: datetime | None
    activated_at: datetime | None
    revoked_at: datetime | None


@dataclass(frozen=True, slots=True)
class LeaseEvidence:
    """Distinguish stored lease evidence from presently eligible authentication."""

    uid: UUID
    machine_uid: UUID
    machine_certificate_uid: UUID
    association_uid: UUID
    authentication_key_uid: UUID
    authority_epoch: int
    fence_counter: int
    created_at: datetime
    lease_expires_at: datetime
    terminated_at: datetime | None
    termination_reason: str | None
    current: bool
    current_lease_expires_at: datetime | None = None
    heartbeat_sequence: int = 0
    closed_intent_number: int = 0
    integration_uid: UUID | None = None


@dataclass(frozen=True, slots=True)
class AuthenticationOperationEvidence:
    """Retain an exact public proposal/receipt but never its execution verifier."""

    uid: UUID
    runtime_uid: UUID
    authentication_key_uid: UUID
    machine_uid: UUID
    machine_certificate_uid: UUID
    association_uid: UUID | None
    authorization_uid: UUID | None
    authority_epoch: int
    purpose: str
    created_at: datetime
    proposal_expires_at: datetime
    verified_at: datetime | None
    approval_expires_at: datetime | None
    outcome: str | None
    resolved_at: datetime | None
    result_session_uid: UUID | None
    proposal: SessionProposal | None


@dataclass(frozen=True, slots=True)
class AuditEvidence:
    """Show only finite known event/status/reason and occurrence time."""

    uid: UUID
    event: str
    outcome: str
    reason: str
    at: datetime
