"""Fence and confirm a restore intent without executing any restoration."""

from hashlib import sha256
from hmac import compare_digest
from uuid import UUID, uuid4

from src.backend.domain.errors.owner_security import (
    OwnerAuthorizationError, OwnerHeldOperationError, OwnerRecoveryRequiredError,
)
from src.backend.domain.owner_audit import (
    AuditActor, AuditEntry, AuditEventKind, AuditOutcome, AuditReason, AuditTarget,
)
from src.backend.domain.owner_security import InstallationSecurity, ProtectedOwnerState, SecurityMode
from src.backend.domain.runtime_trust_inventory import INVENTORY_MAX_ENTRIES, RuntimeTrustInventory
from src.backend.services.contracts.registry_repository import RegistryRepository
from src.backend.services.contracts.runtime_trust_store import RuntimeTrustStore
from src.backend.services.contracts.owner_audit_repository import OwnerAuditStore
from src.backend.services.contracts.owner_operator import OperatorControlReader
from src.backend.services.contracts.owner_security_repository import OwnerSecurityStore
from src.backend.services.contracts.owner_session_repository import OwnerSessionStore
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.owner_transition_authority import require_operator_binding


class OwnerRestoreFence:
    """Commit the database fence before the operator sets the external restore latch."""

    def __init__(
        self, control: OperatorControlReader, intent: OperatorControlReader,
        security: OwnerSecurityStore, clock: OwnerSessionStore,
        audit: OwnerAuditStore, transactions: TransactionManager,
    ) -> None:
        self._control = control
        self._intent = intent
        self._security = security
        self._clock = clock
        self._audit = audit
        self._transactions = transactions

    def prepare(self, uid: UUID, proof: bytes) -> InstallationSecurity:
        """Commit the fenced mode and exact operator audit under the same guard."""
        current, intent = self._authorize(uid, proof)
        if current.mode is not SecurityMode.READY:
            raise OwnerHeldOperationError()
        with self._transactions.transaction():
            guard = self._matched_guard(current, lock=True)
            if guard.mode is not SecurityMode.READY:
                raise OwnerHeldOperationError()
            require_operator_binding(intent, uid, proof, mode=SecurityMode.RECOVERY_PENDING,
                                     database=guard.database, now=self._clock.now())
            self._security.latch_restore(guard.installation_uid, guard.authority_epoch)
            self._audit.append(AuditEntry(
                uuid4(), AuditEventKind.RESTORE_LATCH, AuditActor.OPERATOR, None,
                AuditTarget.INSTALLATION, guard.installation_uid, None, uid,
                AuditOutcome.SUCCEEDED, AuditReason.RECOVERY_REQUIRED,
            ))
            return self._matched_guard(current, lock=False)

    def receipt(self, uid: UUID, proof: bytes) -> InstallationSecurity:
        """Confirm exact committed fencing after acknowledgement loss without replay."""
        current, _ = self._authorize(uid, proof)
        with self._transactions.transaction(read_only=True):
            guard = self._matched_guard(current, lock=False)
            if (
                guard.mode is not SecurityMode.RECOVERY_REQUIRED
                or not self._audit.has_restore_latch(uid, guard.installation_uid)
            ):
                raise OwnerHeldOperationError()
            return guard

    def trust_inventory(self, uid: UUID, proof: bytes, *, trust: RuntimeTrustStore,
                        registry: RegistryRepository) -> RuntimeTrustInventory:
        """Capture only the exact fenced database after the committed restore latch."""
        current,intent = self._authorize(uid,proof)
        if current.mode is not SecurityMode.RECOVERY_REQUIRED or current.restore_intent_uid != uid:
            raise OwnerHeldOperationError()
        with self._transactions.transaction():
            guard = self._matched_guard(current,lock=True)
            if guard.mode is not SecurityMode.RECOVERY_REQUIRED or not self._audit.has_restore_latch(
                uid,guard.installation_uid,
            ):
                raise OwnerHeldOperationError()
            registry.serialize()
            now = self._clock.now()
            require_operator_binding(intent,uid,proof,mode=SecurityMode.RECOVERY_PENDING,
                                     database=guard.database,now=now)
            entries = trust.entries()
            return RuntimeTrustInventory(guard.installation_uid,guard.owner_uid,guard.database,
                                         guard.authority_epoch,uid,uid,None,now,entries,(),trust.pass4_capture(remaining=INVENTORY_MAX_ENTRIES-len(entries)))

    def _authorize(self, uid: UUID, proof: bytes) -> tuple[ProtectedOwnerState, ProtectedOwnerState]:
        """Read both bounded records before taking any database transaction."""
        current = self._control.read_protected()
        intent = self._intent.read_protected()
        cap = intent.capability
        if (
            current.mode not in {SecurityMode.READY, SecurityMode.RECOVERY_REQUIRED}
            or intent.mode is not SecurityMode.RECOVERY_PENDING or intent.pending_operation_uid != uid
            or current.restore_intent_uid not in (None,uid) or intent.restore_intent_uid is not None
            or cap is None or len(proof) != 32 or not compare_digest(sha256(proof).digest(), cap.verifier)
            or intent.database != current.database or intent.owner_uid != current.owner_uid
            or intent.installation_uid != current.installation_uid or intent.authority_epoch != current.authority_epoch
            or intent.recovery_code_uid != current.recovery_code_uid
            or intent.recovery_code_verifier != current.recovery_code_verifier
        ):
            raise OwnerAuthorizationError()
        return current, intent

    def _matched_guard(self, current: ProtectedOwnerState, *, lock: bool) -> InstallationSecurity:
        """Require the live measured DB, Owner and epoch, never a historical row alone."""
        guard = self._security.read_for_transition() if lock else self._security.read()
        if (
            guard is None or guard.installation_uid != current.installation_uid
            or guard.owner_uid != current.owner_uid or guard.authority_epoch != current.authority_epoch
            or guard.database != current.database
        ):
            raise OwnerRecoveryRequiredError()
        return guard
