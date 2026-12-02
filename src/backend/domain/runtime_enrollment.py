"""Describe immutable identity and evidence for an initial Runtime enrollment."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from src.backend.domain.runtime_operation import RuntimeOperationOutcome
from src.backend.domain.runtime_session import RuntimeBinding


@dataclass(frozen=True, slots=True)
class EnrollmentTarget:
    """Bind an enrollment authorization to the exact current Machine association."""

    runtime_uid: UUID
    machine_uid: UUID
    machine_certificate_uid: UUID
    association_uid: UUID | None

    def bind_key(self, key_uid: UUID) -> RuntimeBinding:
        """Name the candidate key without treating its existence as activation."""
        return RuntimeBinding(self.runtime_uid, key_uid, self.machine_uid,
                              self.machine_certificate_uid, self.association_uid)


@dataclass(frozen=True, slots=True)
class EnrollmentAuthorization:
    """Retain only the verifier and provenance of the Owner's one-time grant."""

    uid: UUID
    target: EnrollmentTarget
    owner_operation_uid: UUID
    authority_epoch: int
    verifier: bytes = field(repr=False)
    issued_at: datetime
    expires_at: datetime
    consumed_at: datetime | None = None
    revoked_at: datetime | None = None
    transition_uid: UUID | None = None


class RuntimeKeyState(StrEnum):
    """Distinguish a submitted key from verified active authority."""

    CANDIDATE = "candidate"
    ACTIVE = "active"
    REVOKED = "revoked"


@dataclass(frozen=True, slots=True)
class EnrollmentCandidate:
    """Persist a submitted public key and durable receipt without reusable secrets."""

    operation_uid: UUID
    authorization_uid: UUID
    binding: RuntimeBinding
    authority_epoch: int
    public_spki: bytes
    fingerprint: str
    created_at: datetime
    proof_expires_at: datetime
    recovery_expires_at: datetime
    state: RuntimeKeyState = RuntimeKeyState.CANDIDATE
    outcome: RuntimeOperationOutcome | None = None
    original_challenge_uid: UUID | None = None
    transition_uid: UUID | None = None
