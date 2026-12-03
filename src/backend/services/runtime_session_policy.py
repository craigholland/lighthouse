"""Plan exact Session creation after storage locks, without owning transactions."""

from datetime import datetime, timedelta
from hmac import compare_digest
from uuid import UUID

from src.backend.domain.errors.runtime_session import RuntimeSessionConflictError
from src.backend.domain.runtime_session import (
    RuntimeBinding, RuntimeFence, RuntimeSession, SessionMode, SessionProposal,
)

_SESSION_LEASE = timedelta(seconds=60)
_MAX_COUNTER = (1 << 63) - 1


def plan_session(
    *, operation_uid: UUID, stored: SessionProposal, echoed: SessionProposal,
    binding: RuntimeBinding, stored_binding: RuntimeBinding,
    stored_verifier: bytes, proof_verifier: bytes,
    fence: RuntimeFence, current: RuntimeSession | None,
    now: datetime, proof_deadline: datetime, proposal_deadline: datetime,
    mode: SessionMode, approval_deadline: datetime | None = None,
) -> RuntimeSession:
    """Return the only acceptable lease for the already serialized proposal.

    Args:
        now: Fresh PostgreSQL clock after all relevant locks.
        current: Still-open stored slot even if its lease just expired.
        binding: Exact, currently eligible Runtime/key/Machine/certificate/association.
        approval_deadline: Deadline of an already revalidated Owner approval for
            this exact replacement; absent for ordinary creation.

    The caller must revalidate the installation, proof nonce, original binding
    and approval in the same scope and persist the CAS, closure, new Session,
    result and audit together. This function does not consume or persist anything.

    Raises:
        RuntimeSessionConflictError: Stale, inexact, unapproved or ineligible proposal.
    """
    slot = current.uid if current is not None else None
    expected_counter = stored.expected_fence.counter
    if (now >= min(proof_deadline, proposal_deadline) or stored != echoed or fence != stored.expected_fence
            or binding != stored_binding or slot != stored.expected_session_uid
            or current is not None and (current.terminated_at is not None
                                        or current.binding.runtime_uid != binding.runtime_uid
                                        or current.fence != fence)
            or not 0 <= expected_counter < _MAX_COUNTER
            or stored.proposed_fence != RuntimeFence(fence.authority_epoch, expected_counter + 1)
            or int(stored.proposed_session_uid.version or 0) != 4 or stored.proposed_session_uid == slot
            or (slot is None) != (stored.expected_session_lease_expires_at is None)
            or len(stored_verifier) != 32 or not compare_digest(stored_verifier, proof_verifier)):
        raise RuntimeSessionConflictError()
    live = current is not None and now < current.effective_lease_expires_at
    if mode is SessionMode.CREATE:
        if live or approval_deadline is not None:
            raise RuntimeSessionConflictError()
    elif mode is SessionMode.REPLACE:
        if not live or approval_deadline is None or now >= approval_deadline:
            raise RuntimeSessionConflictError()
    else:
        raise RuntimeSessionConflictError()
    return RuntimeSession(stored.proposed_session_uid, operation_uid, binding, stored.proposed_fence,
                          stored_verifier, now, now + _SESSION_LEASE)
