"""Request-owned Owner write fence and audited result accounting."""

from dataclasses import dataclass, field
from uuid import UUID

from src.backend.domain.errors.github import FlowError
from src.backend.domain.errors.owner_security import (
    OwnerAuthorizationError, OwnerHeldOperationError, OwnerRecoveryRequiredError,
)
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.owner_audit import AuditEventKind, AuditOutcome, AuditReason, AuditTarget
from src.backend.domain.owner_security import ReadyOwnerControl
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.owner_fresh_verification import ClaimedOwnerOperation, OwnerFreshVerification
from src.backend.services.owner_session_authority import OwnerSessionAuthority


@dataclass(frozen=True, slots=True)
class OwnerWriteFence:
    """Carry an admitted operation into the existing workflow's final transaction."""

    authority: OwnerSessionAuthority
    grants: OwnerFreshVerification
    transactions: TransactionManager
    receipt: ClaimedOwnerOperation
    digest: bytes = field(repr=False)
    kind: AuditEventKind
    target: AuditTarget

    def prepare_final(self) -> ReadyOwnerControl:
        """Refresh the protected control snapshot outside a database transaction."""
        return self.authority.read_control()

    def require_final(self, control: ReadyOwnerControl) -> None:
        """Fence revocation and restoration in the same scope as the local write."""
        self.grants.require_claim_in_scope(control, self.digest, self.receipt)

    def record_success(self, target_uid: UUID | None) -> None:
        """Complete the receipt and audit alongside the current transactional mutation."""
        self.grants.complete_in_scope(
            self.receipt, self.kind, self.target, target_uid,
            AuditOutcome.SUCCEEDED, AuditReason.COMPLETED,
        )

    def record_failure(self, cause: Exception) -> None:
        """Record a classified hold or failure after releasing the failed transaction."""
        if ((isinstance(cause, PersistenceError) and cause.outcome_unknown)
                or isinstance(cause, FlowError) and cause.code == "registration_uncertain"):
            outcome, reason = AuditOutcome.UNCERTAIN, AuditReason.UNCERTAIN_COMMIT
        elif isinstance(cause, (OwnerAuthorizationError, OwnerRecoveryRequiredError)):
            outcome, reason = AuditOutcome.FAILED, AuditReason.STALE_AUTHORITY
        elif isinstance(cause, PersistenceError):
            outcome, reason = AuditOutcome.FAILED, AuditReason.PERSISTENCE_FAILURE
        else:
            outcome, reason = AuditOutcome.FAILED, AuditReason.EXTERNAL_FAILURE
        try:
            with self.transactions.transaction():
                self.grants.complete_in_scope(
                    self.receipt, self.kind, self.target, None, outcome, reason,
                )
        except (PersistenceError, OwnerAuthorizationError):
            # The admitted receipt remains held, or already records a committed result.
            raise OwnerHeldOperationError() from None



@dataclass(frozen=True, slots=True)
class OwnerSessionFence:
    """Revalidate ordinary authenticated work before implicit binding changes."""

    authority: OwnerSessionAuthority
    digest: bytes = field(repr=False)

    def prepare_final(self) -> ReadyOwnerControl:
        """Read current protected authority before beginning a write scope."""
        return self.authority.read_control()

    def require_final(self, control: ReadyOwnerControl) -> None:
        """Hold both active Session and installation fencing locks."""
        self.authority.require_in_scope(control, self.digest, lock=True)
