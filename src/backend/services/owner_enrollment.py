"""Verify the one-shot protected Owner enrollment and durable outcome."""

from datetime import datetime, timedelta
from hashlib import sha256
from hmac import compare_digest
from secrets import token_bytes
from uuid import UUID, uuid4

from src.backend.domain.errors.owner_security import OwnerAuthorizationError, OwnerHeldOperationError, OwnerRecoveryRequiredError
from src.backend.domain.owner_audit import (
    AuditActor, AuditEntry, AuditEventKind, AuditOutcome, AuditReason, AuditTarget,
)
from src.backend.domain.owner_ceremony import OwnerAuthenticator
from src.backend.domain.owner_operator import OperatorBinding, OperatorReceipt
from src.backend.domain.owner_security import ProtectedOwnerState, SecurityMode
from src.backend.domain.runtime_trust_inventory import RuntimeTrustInventory
from src.backend.services.contracts.owner_audit_repository import OwnerAuditStore
from src.backend.services.contracts.owner_ceremony_repository import OwnerCeremonyStore
from src.backend.services.contracts.owner_operator import OperatorControlReader, OperatorJournal
from src.backend.services.contracts.owner_security_repository import OwnerSecurityStore
from src.backend.services.contracts.owner_session_repository import OwnerSessionStore
from src.backend.services.contracts.owner_webauthn import OwnerWebAuthnVerifier, VerifiedOwnerCredential
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.owner_operator import OwnerOperator
from src.backend.services.runtime_trust_recovery import RuntimeTrustRecovery

_CHALLENGE_LIFETIME = timedelta(minutes=2)


class OwnerEnrollment:
    """Coordinate protected enrollment without a SQL transaction over crypto or file reads."""

    def __init__(
        self, control: OperatorControlReader, security: OwnerSecurityStore,
        journal: OperatorJournal, sessions: OwnerSessionStore, audit: OwnerAuditStore,
        transactions: TransactionManager, credentials: OwnerCeremonyStore,
        verifier: OwnerWebAuthnVerifier, *, runtime_recovery: RuntimeTrustRecovery | None = None,
    ) -> None:
        self._control = control
        self._security = security
        self._journal = journal
        self._sessions = sessions
        self._audit = audit
        self._transactions = transactions
        self._credentials = credentials
        self._verifier = verifier
        self._runtime_recovery = runtime_recovery
        self._operator = OwnerOperator(control, security, journal, sessions, audit, transactions)

    def begin(self, uid: UUID, proof: bytes, *, mode: SecurityMode) -> str:
        """Admit the protected operation and return its unspent registration options."""
        self._operator.prepare(uid, proof, mode=mode)
        snapshot = self._control.read_protected()
        with self._transactions.transaction():
            op, now = self._operator.current(snapshot, uid, proof)
            state = self._journal.enrollment(uid)
            challenge = state.registration_challenge
            if challenge is None:
                challenge = token_bytes(32)
                self._journal.issue_registration(
                    uid, challenge, min(now + _CHALLENGE_LIFETIME, op.capability.expires_at),
                )
            elif state.registration_attempted is not None or not now < state.registration_expires:
                raise OwnerHeldOperationError()
        return self._verifier.registration_options(op.binding.owner_uid, challenge)

    def register(self, uid: UUID, proof: bytes, response: bytes) -> str:
        """Reserve one attempt, verify registration and stage a separate proof challenge."""
        snapshot = self._control.read_protected()
        with self._transactions.transaction():
            op, now = self._operator.current(snapshot, uid, proof)
            before = self._journal.enrollment(uid)
            self._journal.reserve_registration(uid, now)
        try:
            verified = self._verifier.verify_registration(response, before.registration_challenge)
        except OwnerAuthorizationError:
            self._record_invalid_proof(uid)
            raise
        snapshot = self._control.read_protected()
        with self._transactions.transaction():
            current, now = self._operator.current(snapshot, uid, proof)
            reserved = self._journal.enrollment(uid)
            if (
                current != op or reserved.registration_challenge != before.registration_challenge
                or reserved.registration_attempted is None or not now < reserved.registration_expires
            ):
                raise OwnerHeldOperationError()
            challenge = token_bytes(32)
            self._journal.save_candidate(
                uid, verified.credential_id, verified.public_key, verified.sign_count,
                challenge, min(now + _CHALLENGE_LIFETIME, op.capability.expires_at),
            )
        return self._verifier.assertion_options((verified.credential_id,), challenge)

    def finish(self, uid: UUID, proof: bytes, response: bytes, recovery_uid: UUID) -> OperatorReceipt:
        """Verify a candidate assertion, then atomically advance authority and audit."""
        snapshot = self._control.read_protected()
        if recovery_uid.int == 0 or recovery_uid == snapshot.recovery_code_uid:
            raise OwnerAuthorizationError()
        evidence = self._recovery_evidence(snapshot, uid)
        with self._transactions.transaction():
            op, now = self._operator.current(snapshot, uid, proof)
            candidate = self._journal.enrollment(uid)
            self._journal.reserve_assertion(uid, now)
        verified = VerifiedOwnerCredential(candidate.candidate_id, candidate.candidate_key, candidate.candidate_count)
        try:
            count = self._verifier.verify_assertion(
                response, candidate.assertion_challenge, verified, op.binding.owner_uid,
            )
        except OwnerAuthorizationError:
            self._record_invalid_proof(uid)
            raise
        final_snapshot = self._control.read_protected()
        if final_snapshot != snapshot or self._recovery_evidence(final_snapshot,uid) != evidence:
            raise OwnerHeldOperationError()
        with self._transactions.transaction():
            current, now = self._operator.current(final_snapshot, uid, proof)
            reserved = self._journal.enrollment(uid)
            if (
                current != op or reserved.assertion_challenge != candidate.assertion_challenge
                or reserved.candidate_id != candidate.candidate_id or reserved.candidate_key != candidate.candidate_key
                or reserved.candidate_count != candidate.candidate_count or reserved.assertion_attempted is None
            ):
                raise OwnerHeldOperationError()
            digest = None
            if evidence is not None:
                self._runtime_recovery.serialize()
                latest,now = self._operator.current(final_snapshot,uid,proof)
                if latest != op or reserved.assertion_expires is None or now >= reserved.assertion_expires:
                    raise OwnerHeldOperationError()
                retired = self._runtime_recovery.reconcile(op.binding,evidence,now)
                latest,now = self._operator.current(final_snapshot,uid,proof)
                if latest != op or now >= reserved.assertion_expires:
                    raise OwnerHeldOperationError()
                digest = retired.inventory_digest
                self._audit.append(AuditEntry(
                    uuid4(),AuditEventKind.RUNTIME_AUTHORITY_RETIRE,AuditActor.OWNER,op.binding.owner_uid,
                    AuditTarget.INSTALLATION,op.binding.installation_uid,None,uid,
                    AuditOutcome.SUCCEEDED,AuditReason.COMPLETED,
                ))
            self._activate(op.binding, recovery_uid, now, verified, count)
        return OperatorReceipt(op.binding, recovery_uid, now,digest)

    def receipt(self, uid: UUID, proof: bytes) -> OperatorReceipt:
        """Confirm a committed pending operation without renewing or consuming authority."""
        snapshot = self._control.read_protected()
        capability = snapshot.capability
        if (
            snapshot.pending_operation_uid != uid or capability is None or len(proof) != 32
            or not compare_digest(sha256(proof).digest(), capability.verifier)
        ):
            raise OwnerAuthorizationError()
        evidence = self._recovery_evidence(snapshot,uid)
        with self._transactions.transaction(read_only=True):
            operation = self._journal.read(uid)
            guard = self._security.read()
            if operation is None or operation.committed_at is None or guard is None:
                raise OwnerHeldOperationError()
            binding = operation.binding
            if (
                snapshot.capability != operation.capability or snapshot.pending_operation_uid != uid
                or snapshot.mode is not binding.mode or snapshot.database != binding.database
                or snapshot.installation_uid != binding.installation_uid or snapshot.owner_uid != binding.owner_uid
                or snapshot.pending_authority_epoch != binding.next_epoch
                or snapshot.authority_epoch != binding.prior_epoch
                or guard.mode is not SecurityMode.READY or guard.database != binding.database
                or guard.installation_uid != binding.installation_uid or guard.owner_uid != binding.owner_uid
                or guard.authority_epoch != binding.next_epoch
            ):
                raise OwnerAuthorizationError()
            result = self._journal.enrollment(uid)
            if result.recovery_code_uid is None:
                raise OwnerHeldOperationError()
            digest = None if evidence is None else self._runtime_recovery.receipt(binding,evidence).inventory_digest
            return OperatorReceipt(binding, result.recovery_code_uid, operation.committed_at,digest)

    def _recovery_evidence(self, snapshot: ProtectedOwnerState, uid: UUID) -> tuple[RuntimeTrustInventory,str] | None:
        """Read protected evidence only outside SQL and require it for every exceptional recovery."""
        if snapshot.mode is SecurityMode.BOOTSTRAP_PENDING:
            return None
        if (snapshot.mode is not SecurityMode.RECOVERY_PENDING or snapshot.pending_operation_uid != uid
                or snapshot.pending_authority_epoch is None or self._runtime_recovery is None):
            raise OwnerRecoveryRequiredError()
        return self._runtime_recovery.prepare(OperatorBinding(
            uid,snapshot.installation_uid,snapshot.owner_uid,snapshot.authority_epoch,
            snapshot.pending_authority_epoch,snapshot.database,snapshot.mode,
        ),snapshot.restore_intent_uid)

    def _activate(
        self, binding: OperatorBinding, recovery_uid: UUID, now: datetime,
        verified: VerifiedOwnerCredential, count: int,
    ) -> None:
        """Commit identity, Owner key, stale-authority retirement and durable receipt."""
        self._security.activate(binding.installation_uid, binding.owner_uid, binding.next_epoch, mode=binding.mode)
        self._sessions.revoke_owner(binding.owner_uid, now)
        self._credentials.install_verified(OwnerAuthenticator(
            uuid4(), binding.owner_uid, verified.credential_id, verified.public_key, count,
        ), now)
        self._journal.commit(binding.operation_uid, recovery_uid, now)
        self._audit.append(AuditEntry(
            uuid4(),
            AuditEventKind.BOOTSTRAP if binding.mode is SecurityMode.BOOTSTRAP_PENDING else AuditEventKind.RECOVERY,
            AuditActor.OWNER, binding.owner_uid, AuditTarget.INSTALLATION, binding.installation_uid,
            None, binding.operation_uid, AuditOutcome.SUCCEEDED, AuditReason.COMPLETED,
        ))

    def _record_invalid_proof(self, uid: UUID) -> None:
        """Append a sanitized denial without rolling back the one-shot reservation."""
        with self._transactions.transaction():
            self._audit.append(AuditEntry(
                uuid4(), AuditEventKind.SECURITY_TRANSITION, AuditActor.UNVERIFIED, None,
                AuditTarget.CEREMONY, None, None, uid, AuditOutcome.DENIED, AuditReason.INVALID_PROOF,
            ))
