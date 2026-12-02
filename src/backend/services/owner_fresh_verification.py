"""Fresh Owner verification and one-use admission for exact operations."""

from dataclasses import dataclass, replace
from datetime import timedelta
from secrets import token_bytes
from uuid import UUID, uuid4

from src.backend.domain.errors.owner_security import OwnerAuthorizationError, OwnerHeldOperationError
from src.backend.domain.owner_audit import (
    AuditActor, AuditEntry, AuditEventKind, AuditOutcome, AuditReason, AuditTarget,
)
from src.backend.domain.owner_grant import OwnerGrant, OwnerOperation
from src.backend.domain.owner_security import ReadyOwnerControl
from src.backend.services.contracts.owner_audit_repository import OwnerAuditStore
from src.backend.services.contracts.owner_ceremony_repository import OwnerCeremonyStore
from src.backend.services.contracts.owner_grant_repository import OwnerGrantStore
from src.backend.services.contracts.owner_session_repository import OwnerSessionStore
from src.backend.services.contracts.owner_webauthn import OwnerWebAuthnVerifier, VerifiedOwnerCredential
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.owner_session_authority import (
    OwnerPrincipal, OwnerSessionAuthority, digest_owner_bearer,
)

_FRESH = timedelta(minutes=2)
_MAX_ISSUED = 8


@dataclass(frozen=True, slots=True)
class ClaimedOwnerOperation:
    """Server-held receipt for an admitted operation, not a caller-supplied token."""

    grant_uid: UUID
    operation: OwnerOperation
    principal: OwnerPrincipal


class OwnerFreshVerification:
    """Separate proof, admission and observed outcome without spanning external I/O."""

    def __init__(
        self, authority: OwnerSessionAuthority, sessions: OwnerSessionStore, grants: OwnerGrantStore,
        ceremonies: OwnerCeremonyStore, verifier: OwnerWebAuthnVerifier,
        audit: OwnerAuditStore, transactions: TransactionManager,
    ) -> None:
        """Bind the verifier and all worker-local transaction capabilities."""
        self._authority = authority
        self._sessions = sessions
        self._grants = grants
        self._ceremonies = ceremonies
        self._verifier = verifier
        self._audit = audit
        self._transactions = transactions

    def begin(self, bearer: str, operation: OwnerOperation) -> str:
        """Create a challenge bound to the exact operation and active native Session."""
        if (
            operation.method not in {"POST", "PATCH", "PUT", "DELETE"}
            or not operation.path.startswith("/api/")
            or not 0 < len(operation.path) <= 256
            or not operation.path.isascii()
            or any(ord(c) < 33 for c in operation.path)
            or any(c in operation.path for c in "?#%\\")
            or len(operation.body_digest) != 32
        ):
            raise OwnerAuthorizationError()
        digest = digest_owner_bearer(bearer)
        control = self._authority.read_control()
        with self._transactions.transaction():
            principal = self._authority.require_in_scope(control, digest, lock=True)
            now = self._sessions.now()
            if self._grants.get_by_operation(operation.uid) is not None:
                raise OwnerHeldOperationError()
            if self._grants.count_issued(principal.session_uid, now - _FRESH) >= _MAX_ISSUED:
                raise OwnerAuthorizationError()
            ids = self._ceremonies.active_credentials(principal.owner_uid)
            grant = OwnerGrant(
                uuid4(), operation, principal.session_uid, principal.authority_epoch,
                token_bytes(32), now, now + _FRESH,
            )
            options = self._verifier.assertion_options(ids, grant.challenge)
            self._grants.issue(grant)
        return options

    def finish(
        self, bearer: str, operation: OwnerOperation, credential_id: bytes, response: bytes,
    ) -> None:
        """Verify the bound assertion outside SQL, then revalidate before storing approval."""
        digest = digest_owner_bearer(bearer)
        control = self._authority.read_control()
        with self._transactions.transaction():
            principal = self._authority.require_in_scope(control, digest, lock=True)
            now = self._sessions.now()
            grant = self._bound(operation, principal, now)
            if not 0 < len(credential_id) <= 1024:
                raise OwnerAuthorizationError()
            key = self._ceremonies.credential(principal.owner_uid, credential_id)
            if key is None:
                raise OwnerAuthorizationError()
            self._grants.reserve(grant.uid, now)
            reserved = replace(grant, attempted_at=now)
        count = self._verifier.verify_assertion(
            response, reserved.challenge,
            VerifiedOwnerCredential(key.credential_id, key.public_key, key.sign_count),
            principal.owner_uid,
        )
        control = self._authority.read_control()
        with self._transactions.transaction():
            current = self._authority.require_in_scope(control, digest, lock=True)
            now = self._sessions.now()
            if current != principal or self._bound(operation, current, now) != reserved:
                raise OwnerAuthorizationError()
            self._ceremonies.advance_counter(key, count)
            self._grants.verify(reserved.uid, now)

    def claim(self, bearer: str, operation: OwnerOperation) -> ClaimedOwnerOperation:
        """Commit one admission before external I/O, or hold a repeat."""
        digest = digest_owner_bearer(bearer)
        control = self._authority.read_control()
        with self._transactions.transaction():
            return self.claim_in_scope(control, digest, operation)

    def claim_in_scope(
        self, control: ReadyOwnerControl, digest: bytes, operation: OwnerOperation,
    ) -> ClaimedOwnerOperation:
        """Admit a verified operation in an existing transaction before its mutation."""
        principal = self._authority.require_in_scope(control, digest, lock=True)
        now = self._sessions.now()
        grant = self._bound(operation, principal, now)
        if grant.claimed_at is not None:
            raise OwnerHeldOperationError()
        if grant.verified_at is None:
            raise OwnerAuthorizationError()
        self._grants.claim(grant.uid, now)
        self._audit.append(AuditEntry(
            uuid4(), AuditEventKind.GRANT_CONSUMED, AuditActor.OWNER, principal.owner_uid,
            AuditTarget.CEREMONY, grant.uid, principal.session_uid, operation.uid,
            AuditOutcome.ADMITTED, AuditReason.ADMITTED,
        ))
        return ClaimedOwnerOperation(grant.uid, operation, principal)

    def require_claim_in_scope(
        self, control: ReadyOwnerControl, digest: bytes, receipt: ClaimedOwnerOperation,
    ) -> None:
        """Recheck current Session and grant after external work, in the final write scope."""
        principal = self._authority.require_in_scope(control, digest, lock=True)
        grant = self._bound(receipt.operation, principal, self._sessions.now())
        if (
            principal != receipt.principal or grant.uid != receipt.grant_uid
            or grant.claimed_at is None or grant.outcome is not None
        ):
            raise OwnerAuthorizationError()

    def complete_in_scope(
        self, receipt: ClaimedOwnerOperation, kind: AuditEventKind, target: AuditTarget,
        target_uid: UUID | None, outcome: AuditOutcome, reason: AuditReason,
    ) -> None:
        """Record a terminal result and audit in the caller's transaction.

        Local writes must call require_claim_in_scope before changing any state
        in this same transaction. Reporting an external result is not authority
        to perform a local write and must use a separate short transaction.
        """
        if outcome not in (AuditOutcome.SUCCEEDED, AuditOutcome.FAILED, AuditOutcome.UNCERTAIN):
            raise ValueError("Only an observed terminal result can complete an Owner operation.")
        self._grants.complete(receipt.grant_uid, outcome.value)
        principal = receipt.principal
        self._audit.append(AuditEntry(
            uuid4(), kind, AuditActor.OWNER, principal.owner_uid, target, target_uid,
            principal.session_uid, receipt.operation.uid, outcome, reason,
        ))

    def _bound(self, operation: OwnerOperation, principal: OwnerPrincipal, now) -> OwnerGrant:
        """Resolve only the matching operation ID, Session, request and epoch."""
        grant = self._grants.get_by_operation(operation.uid)
        if grant is None:
            raise OwnerAuthorizationError()
        if (
            grant.operation != operation or grant.session_uid != principal.session_uid
            or grant.epoch != principal.authority_epoch
        ):
            raise OwnerAuthorizationError()
        if not grant.binds(operation, principal.session_uid, principal.authority_epoch, now):
            if grant.claimed_at is not None:
                raise OwnerHeldOperationError()
            raise OwnerAuthorizationError()
        return grant
