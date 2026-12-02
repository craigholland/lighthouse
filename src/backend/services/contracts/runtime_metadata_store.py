"""Read only explicitly public Runtime and Machine evidence."""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from src.backend.domain.machine_certificate import MachineCertificate
from src.backend.domain.runtime_authentication_metadata import (
    AuditEvidence, AuthenticationOperationEvidence, AuthorizationEvidence, KeyEvidence, LeaseEvidence,
)
from src.backend.domain.runtime_key_transition import RuntimeKeyTransition


class RuntimeMetadataStore(Protocol):
    """Use the caller's Owner-checked read scope; never read opaque proof material."""

    def certificates(self, machine_uid: UUID) -> tuple[MachineCertificate,...]:
        """Read public leaf history for one exact Machine."""
        ...

    def authorizations(self, runtime_uid: UUID) -> tuple[AuthorizationEvidence,...]:
        """Read finite one-use authorization history, never tokens or verifiers."""
        ...

    def keys(self, runtime_uid: UUID) -> tuple[KeyEvidence,...]:
        """Read public fingerprints and states, never key bytes."""
        ...

    def leases(self, runtime_uid: UUID, epoch: int, now: datetime) -> tuple[LeaseEvidence,...]:
        """Read live eligibility against the exact bound graph and stored lease history."""
        ...

    def operations(self, runtime_uid: UUID) -> tuple[AuthenticationOperationEvidence,...]:
        """Read bounded public operations available for reconciliation or approval."""
        ...

    def operation(self, uid: UUID) -> AuthenticationOperationEvidence | None:
        """Read one exact public proposal and original durable result."""
        ...

    def transitions(self, runtime_uid: UUID) -> tuple[RuntimeKeyTransition,...]:
        """Read bounded immutable transition intent and state."""
        ...

    def audits(self, runtime_uid: UUID) -> tuple[AuditEvidence,...]:
        """Read recognized finite audit vocabulary, not check bodies or secret payloads."""
        ...
