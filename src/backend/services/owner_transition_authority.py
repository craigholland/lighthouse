"""Validate narrow operation authority from fresh protected control state."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from src.backend.domain.errors.owner_security import OwnerAuthorizationError
from src.backend.domain.owner_security import DatabaseIdentity, ProtectedOwnerState, SecurityMode

_OPERATOR_MODES = frozenset({
    SecurityMode.BOOTSTRAP_PENDING, SecurityMode.SECURITY_PENDING, SecurityMode.RECOVERY_PENDING,
})


@dataclass(frozen=True, slots=True)
class OperatorBinding:
    """An authenticated one-operation binding, not a Session or reusable grant."""

    operation_uid: UUID
    installation_uid: UUID
    owner_uid: UUID
    prior_epoch: int
    next_epoch: int
    database: DatabaseIdentity
    mode: SecurityMode


def require_operator_binding(
    state: ProtectedOwnerState, operation_uid: UUID, proof: bytes, *,
    mode: SecurityMode, database: DatabaseIdentity, now: datetime,
) -> OperatorBinding:
    """Validate a named operation against its exact mode, measured store and DB clock.

    Read the protected snapshot outside SQL. Call inside the appropriate operation
    guard, using fresh database identity and time. The caller still has to enforce
    durable replay protection and revalidate current authority before any commit.
    """
    capability = state.capability
    if (
        mode not in _OPERATOR_MODES or state.mode is not mode
        or state.database != database or state.pending_operation_uid != operation_uid
        or state.pending_authority_epoch is None or capability is None
        or not capability.permits(proof, now)
    ):
        raise OwnerAuthorizationError()
    return OperatorBinding(
        operation_uid, state.installation_uid, state.owner_uid,
        state.authority_epoch, state.pending_authority_epoch, database, mode,
    )
