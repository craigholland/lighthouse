"""Admit exact protected operations without granting ordinary Owner authority."""

from datetime import datetime
from hashlib import sha256
from hmac import compare_digest
from uuid import UUID, uuid4

from src.backend.domain.errors.owner_security import (
    OwnerAuthorizationError, OwnerHeldOperationError, OwnerRecoveryRequiredError,
)
from src.backend.domain.owner_audit import (
    AuditActor, AuditEntry, AuditEventKind, AuditOutcome, AuditReason, AuditTarget,
)
from src.backend.domain.owner_operator import OperatorBinding, OperatorOperation
from src.backend.domain.owner_security import InstallationSecurity, ProtectedOwnerState, SecurityMode
from src.backend.domain.runtime_trust_inventory import INVENTORY_MAX_ENTRIES, RuntimeTrustInventory
from src.backend.services.contracts.registry_repository import RegistryRepository
from src.backend.services.contracts.runtime_trust_store import RuntimeTrustStore
from src.backend.services.contracts.owner_audit_repository import OwnerAuditStore
from src.backend.services.contracts.owner_operator import OperatorControlReader, OperatorJournal
from src.backend.services.contracts.owner_security_repository import OwnerSecurityStore
from src.backend.services.contracts.owner_session_repository import OwnerSessionStore
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.owner_transition_authority import require_operator_binding


class OwnerOperator:
    """Coordinate the fixed-purpose journal with the conflicting installation gate."""

    def __init__(
        self, control: OperatorControlReader, security: OwnerSecurityStore,
        journal: OperatorJournal, sessions: OwnerSessionStore, audit: OwnerAuditStore,
        transactions: TransactionManager,
    ) -> None:
        self._control = control
        self._security = security
        self._journal = journal
        self._sessions = sessions
        self._audit = audit
        self._transactions = transactions

    def prepare(self, operation_uid: UUID, proof: bytes, *, mode: SecurityMode) -> OperatorBinding:
        """Admit bootstrap or protected recovery; do not issue any Owner authority."""
        if mode not in {SecurityMode.BOOTSTRAP_PENDING, SecurityMode.RECOVERY_PENDING}:
            raise OwnerAuthorizationError()
        snapshot = self._control.read_protected()
        with self._transactions.transaction():
            self._journal.serialize()
            guard = self._security.read_for_transition()
            actual = guard.database if guard is not None else self._security.current_database()
            now = self._sessions.now()
            binding = require_operator_binding(
                snapshot, operation_uid, proof, mode=mode, database=actual, now=now,
            )
            active = self._journal.pending()
            if active is not None:
                if active.binding != binding or active.capability != snapshot.capability:
                    raise OwnerHeldOperationError()
                self._require_pending_guard(binding, guard)
                return binding
            if self._journal.read(operation_uid) is not None:
                raise OwnerHeldOperationError()
            if mode is SecurityMode.BOOTSTRAP_PENDING:
                if guard is not None:
                    raise OwnerRecoveryRequiredError()
            else:
                if (
                    guard is None or guard.mode not in {SecurityMode.READY, SecurityMode.RECOVERY_REQUIRED}
                    or guard.installation_uid != binding.installation_uid or guard.owner_uid != binding.owner_uid
                    or guard.authority_epoch > binding.prior_epoch
                ):
                    raise OwnerRecoveryRequiredError()
                self._security.admit_recovery(guard.installation_uid)
            self._journal.add(OperatorOperation(binding, snapshot.capability, now))
            self._audit.append(AuditEntry(
                uuid4(), AuditEventKind.BOOTSTRAP if mode is SecurityMode.BOOTSTRAP_PENDING else AuditEventKind.RECOVERY,
                AuditActor.OPERATOR, None, AuditTarget.INSTALLATION, binding.installation_uid,
                None, operation_uid, AuditOutcome.ADMITTED, AuditReason.ADMITTED,
            ))
            return binding

    def current(
        self, snapshot: ProtectedOwnerState, uid: UUID, proof: bytes,
    ) -> tuple[OperatorOperation, datetime]:
        """Recheck protected authority in the caller's locked write scope."""
        self._journal.serialize()
        guard = self._security.read_for_transition()
        actual = guard.database if guard is not None else self._security.current_database()
        now = self._sessions.now()
        binding = require_operator_binding(snapshot, uid, proof, mode=snapshot.mode, database=actual, now=now)
        active = self._journal.pending()
        if active is None or active.binding != binding or active.capability != snapshot.capability:
            raise OwnerHeldOperationError()
        self._require_pending_guard(binding, guard)
        return active, now

    def trust_inventory(self, uid: UUID, proof: bytes, *, trust: RuntimeTrustStore,
                        registry: RegistryRepository) -> RuntimeTrustInventory:
        """Capture trust after the non-restore pending guard, never from an older restored epoch."""
        snapshot = self._control.read_protected()
        if snapshot.restore_intent_uid is not None:
            raise OwnerRecoveryRequiredError()
        self.prepare(uid,proof,mode=SecurityMode.RECOVERY_PENDING)
        if self._control.read_protected()!=snapshot:
            raise OwnerHeldOperationError()
        with self._transactions.transaction():
            op,_ = self.current(snapshot,uid,proof)
            guard = self._security.read()
            if guard is None or guard.authority_epoch != op.binding.prior_epoch:
                raise OwnerRecoveryRequiredError()
            registry.serialize()
            current,now = self.current(snapshot,uid,proof)
            if current!=op:
                raise OwnerHeldOperationError()
            b = op.binding
            entries = trust.entries()
            return RuntimeTrustInventory(b.installation_uid,b.owner_uid,b.database,b.prior_epoch,uid,None,uid,
                                         now,entries,(),trust.pass4_capture(remaining=INVENTORY_MAX_ENTRIES-len(entries)))

    def abandon_expired(self, uid: UUID, proof: bytes) -> OperatorBinding:
        """Retire only an expired uncommitted operation; never reopen ordinary access."""
        snapshot = self._control.read_protected()
        capability = snapshot.capability
        if (
            capability is None or snapshot.pending_operation_uid != uid
            or snapshot.mode not in {SecurityMode.BOOTSTRAP_PENDING, SecurityMode.RECOVERY_PENDING}
            or len(proof) != 32 or not compare_digest(sha256(proof).digest(), capability.verifier)
        ):
            raise OwnerAuthorizationError()
        with self._transactions.transaction():
            self._journal.serialize()
            guard = self._security.read_for_transition()
            now = self._sessions.now()
            known = self._journal.read(uid)
            if known is None or known.committed_at is not None or capability.expires_at > now:
                raise OwnerHeldOperationError()
            binding = known.binding
            database = guard.database if guard is not None else self._security.current_database()
            if (
                known.capability != capability or binding.mode is not snapshot.mode
                or binding.database != database or binding.database != snapshot.database
                or binding.installation_uid != snapshot.installation_uid or binding.owner_uid != snapshot.owner_uid
                or binding.prior_epoch != snapshot.authority_epoch or binding.next_epoch != snapshot.pending_authority_epoch
            ):
                raise OwnerAuthorizationError()
            if known.abandoned_at is not None:
                if binding.mode is SecurityMode.RECOVERY_PENDING and guard is not None and (
                    guard.mode is SecurityMode.RECOVERY_REQUIRED
                    and guard.installation_uid == binding.installation_uid
                    and guard.owner_uid == binding.owner_uid
                    and guard.authority_epoch <= binding.prior_epoch
                ):
                    return binding
                if binding.mode is SecurityMode.BOOTSTRAP_PENDING and guard is None:
                    return binding
                raise OwnerHeldOperationError()
            self._require_pending_guard(binding, guard)
            self._journal.abandon_expired(uid, now)
            if binding.mode is SecurityMode.RECOVERY_PENDING:
                self._security.hold_abandoned_recovery(binding.installation_uid)
            self._audit.append(AuditEntry(
                uuid4(), AuditEventKind.OPERATOR_ABANDONED, AuditActor.OPERATOR, None,
                AuditTarget.INSTALLATION, binding.installation_uid, None, uid,
                AuditOutcome.SUCCEEDED, AuditReason.RECOVERY_REQUIRED,
            ))
            return binding

    @staticmethod
    def _require_pending_guard(binding: OperatorBinding, guard: InstallationSecurity | None) -> None:
        """An exact retry may observe admission, not prepare again or replace the guard."""
        if binding.mode is SecurityMode.BOOTSTRAP_PENDING and guard is None:
            return
        if (
            guard is None or guard.mode is not SecurityMode.RECOVERY_PENDING
            or guard.installation_uid != binding.installation_uid
            or guard.owner_uid != binding.owner_uid or guard.authority_epoch > binding.prior_epoch
            or binding.mode is not SecurityMode.RECOVERY_PENDING
        ):
            raise OwnerRecoveryRequiredError()
