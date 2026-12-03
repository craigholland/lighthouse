"""Apply Runtime Session operations with one serialized PostgreSQL commit."""

from dataclasses import replace
from datetime import datetime, timedelta
from hashlib import sha256
from hmac import compare_digest
from secrets import token_bytes
from uuid import UUID, uuid4

from src.backend.domain.errors.runtime_proof import RuntimeProofError
from src.backend.domain.errors.runtime_session import RuntimeSessionConflictError
from src.backend.domain.owner_audit import AuditActor, AuditEntry, AuditEventKind, AuditOutcome, AuditReason, AuditTarget
from src.backend.domain.owner_security import ReadyOwnerControl
from src.backend.domain.runtime_operation import (
    ActiveRuntimeAuthority, RuntimeChallenge, RuntimeOperationOutcome, RuntimeProofPurpose, SessionOperation,
)
from src.backend.domain.runtime_proof import VerifiedRuntimeProof
from src.backend.domain.runtime_session import RuntimeBinding, RuntimeFence, RuntimeSession, SessionMode, SessionProposal
from src.backend.services.contracts.owner_audit_repository import OwnerAuditStore
from src.backend.services.contracts.owner_control import OwnerControlReader
from src.backend.services.contracts.owner_security_repository import OwnerSecurityStore
from src.backend.services.contracts.owner_session_repository import OwnerSessionStore
from src.backend.services.contracts.registry_repository import RegistryRepository
from src.backend.services.contracts.runtime_session_store import RuntimeSessionStore
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.models.runtime_sessions import (
    FenceView, RuntimeSessionCurrentView, RuntimeSessionView, SessionChallengeInput, SessionChallengeView, SessionDecisionView,
    SessionProposalView, SignedSessionInput, decode_256, encode_256,
)
from src.backend.services.owner_admission import require_ready_installation
from src.backend.services.owner_write_fence import OwnerWriteFence
from src.backend.services.runtime_session_policy import plan_session

_NEW = {RuntimeProofPurpose.SESSION_CREATE: SessionMode.CREATE,
        RuntimeProofPurpose.SESSION_REPLACEMENT_PROPOSAL: SessionMode.REPLACE}
_FINAL = {RuntimeProofPurpose.SESSION_CREATE: SessionMode.CREATE,
          RuntimeProofPurpose.SESSION_REPLACE: SessionMode.REPLACE}
_EVENT = {
    RuntimeProofPurpose.SESSION_CREATE: AuditEventKind.RUNTIME_SESSION_CREATE,
    RuntimeProofPurpose.SESSION_REPLACE: AuditEventKind.RUNTIME_SESSION_REPLACE,
    RuntimeProofPurpose.SESSION_REPLACEMENT_PROPOSAL: AuditEventKind.RUNTIME_REPLACEMENT_PREPARE,
    RuntimeProofPurpose.OPERATION_RECOVERY: AuditEventKind.RUNTIME_RESULT_RECOVER,
    RuntimeProofPurpose.SESSION_INSPECT: AuditEventKind.RUNTIME_SESSION_INSPECT,
}


def _reject() -> RuntimeProofError:
    """Return a sanitized proof-context failure without authority identifiers."""
    return RuntimeProofError("Runtime proof rejected")


def _audience(control: ReadyOwnerControl) -> str:
    """Produce the only allowed audience for this measured installation."""
    return f"urn:lighthouse:installation:{control.installation_uid}:runtime:v1"


def _current(session: RuntimeSession, authority: ActiveRuntimeAuthority, now: datetime) -> bool:
    """Check exact live lease and public binding without mutating a Session."""
    return (session.terminated_at is None and now < session.effective_lease_expires_at
            and authority.binding == session.binding and authority.fence == session.fence
            and authority.integration_uid == session.integration_uid)


class RuntimeSessions:
    """Own proof issuance and durable Session outcomes, not TLS or encoding."""

    def __init__(self, store: RuntimeSessionStore, registry: RegistryRepository, security: OwnerSecurityStore,
                 control: OwnerControlReader, owner_sessions: OwnerSessionStore, audit: OwnerAuditStore,
                 transactions: TransactionManager) -> None:
        """Inject one graph of explicitly scoped storage capabilities."""
        self._store, self._registry, self._security = store, registry, security
        self._control, self._owner_sessions, self._audit, self._transactions = control, owner_sessions, audit, transactions

    def public_key(self, request: SignedSessionInput, machine_fingerprint: str) -> bytes:
        """Resolve eligible public proof material; release SQL before verification."""
        context = self._control.read_ready()
        with self._transactions.transaction(read_only=True):
            require_ready_installation(context, self._security.read())
            authority = self._authority(context, request, machine_fingerprint, lock=False)
            if not authority.certificate_not_before <= self._store.now() < authority.certificate_not_after:
                raise _reject()
            return authority.public_spki

    def _authority(self, context: ReadyOwnerControl, request: SignedSessionInput | SessionChallengeInput,
                   fingerprint: str, *, lock: bool) -> ActiveRuntimeAuthority:
        """Require one exact current eligible credential/certificate/association tuple."""
        result = self._store.authority(request.native_binding(), lock=lock)
        if (result is None or result.machine_fingerprint != fingerprint
                or request.audience != _audience(context)
                or request.authority_epoch != context.authority_epoch
                or result.fence.authority_epoch != context.authority_epoch
                or result.integration_uid != request.integration_uid):
            raise _reject()
        return result

    def _session_operation(
        self, request: SessionChallengeInput, authority: ActiveRuntimeAuthority, now: datetime,
        existing: SessionOperation | None, slot: RuntimeSession | None,
    ) -> SessionOperation:
        """Reuse only the exact proposal or create an unproven one with no authority."""
        verifier = decode_256(request.execution_verifier)
        if existing is None:
            if (request.purpose not in _NEW or authority.fence.counter >= 2**63-1
                    or request.purpose is RuntimeProofPurpose.SESSION_REPLACEMENT_PROPOSAL
                    and (slot is None or slot.uid != request.session_uid or not _current(slot, authority, now))):
                raise _reject()
            proposal = SessionProposal(
                slot.uid if slot else None, slot.effective_lease_expires_at if slot else None,
                authority.fence, uuid4(), RuntimeFence(authority.fence.authority_epoch, authority.fence.counter+1),
            )
            existing = SessionOperation(request.operation_uid, authority.binding, _NEW[request.purpose], verifier,
                                        now, now+timedelta(minutes=15), now+timedelta(hours=24), proposal,
                                        integration_uid=authority.integration_uid)
            self._store.add_operation(existing)
            return existing
        if (existing.binding != authority.binding or existing.integration_uid != authority.integration_uid
                or existing.proposal.expected_fence.authority_epoch != authority.fence.authority_epoch):
            raise _reject()
        if request.purpose is RuntimeProofPurpose.OPERATION_RECOVERY and now >= existing.recovery_expires_at:
            return existing
        expected_verifier = (slot.current_execution_verifier if slot is not None
                             and request.purpose is RuntimeProofPurpose.SESSION_INSPECT else existing.execution_verifier)
        if expected_verifier is None or not compare_digest(expected_verifier, verifier):
            raise _reject()
        if request.purpose in _NEW or request.purpose is RuntimeProofPurpose.SESSION_REPLACE:
            required = _NEW.get(request.purpose, SessionMode.REPLACE)
            if (existing.mode is not required or existing.outcome is not None or now >= existing.proposal_expires_at
                    or required is SessionMode.REPLACE and existing.proposal.expected_session_uid != request.session_uid):
                raise _reject()
            if (request.purpose is RuntimeProofPurpose.SESSION_REPLACE and
                    (existing.approval_expires_at is None or now >= existing.approval_expires_at)):
                raise _reject()
        elif request.purpose is RuntimeProofPurpose.SESSION_INSPECT:
            if (slot is None or existing.result_session_uid != request.session_uid
                    or slot.uid != request.session_uid or not _current(slot, authority, now)):
                raise _reject()
        elif request.purpose is not RuntimeProofPurpose.OPERATION_RECOVERY:
            raise _reject()
        return existing

    def issue_challenge(self, request: SessionChallengeInput, machine_fingerprint: str) -> SessionChallengeView:
        """Persist one bounded nonce and return exact unsigned proposal context."""
        data = SessionChallengeInput.model_validate(request)
        context = self._control.read_ready()
        with self._transactions.transaction():
            require_ready_installation(context, self._security.read(lock_for_admission=True))
            self._registry.serialize()
            authority = self._authority(context, data, machine_fingerprint, lock=True)
            existing = self._store.operation(data.operation_uid, lock=True)
            slot = self._store.active_slot(data.runtime_uid)
            history = (self._store.result_session(existing.result_session_uid, lock=True)
                       if existing is not None and existing.result_session_uid is not None else None)
            now = self._store.now()
            if not authority.certificate_not_before <= now < authority.certificate_not_after:
                raise _reject()
            counts = self._store.challenge_counts(authority.binding, now)
            if any(count >= limit for count, limit in zip(counts,(30,120,4,256),strict=True)):
                raise _reject()
            op = self._session_operation(data, authority, now, existing, slot)
            expires = min(now+timedelta(seconds=60), authority.certificate_not_after)
            if data.purpose is RuntimeProofPurpose.SESSION_INSPECT:
                expires = min(expires, slot.effective_lease_expires_at)
            elif data.purpose is RuntimeProofPurpose.OPERATION_RECOVERY:
                if now < op.recovery_expires_at:
                    expires = min(expires, op.recovery_expires_at)
                else:
                    history = None
            else:
                expires = min(expires, op.proposal_expires_at)
                if data.purpose is RuntimeProofPurpose.SESSION_REPLACE:
                    expires = min(expires, op.approval_expires_at)
            if int(expires.timestamp()) <= int(now.timestamp()):
                raise _reject()
            raw = token_bytes(32)
            challenge = RuntimeChallenge(uuid4(), op.uid, op.binding, context.authority_epoch,
                                         data.purpose, sha256(raw).digest(), now, expires)
            self._store.add_challenge(challenge)
            proposal = op.proposal if data.purpose in (_NEW.keys() | _FINAL.keys()) else None
            if proposal is not None and op.original_challenge_uid is None:
                if not self._store.mark_initial_challenge(op.uid, challenge.uid):
                    raise RuntimeSessionConflictError()
            if data.purpose is RuntimeProofPurpose.SESSION_INSPECT:
                history = slot
            return SessionChallengeView(
                challenge_uid=challenge.uid, nonce=encode_256(raw), issued_at=int(now.timestamp()),
                expires_at=int(expires.timestamp()), purpose=data.purpose, operation_uid=op.uid,
                runtime_uid=data.runtime_uid, authentication_key_uid=data.authentication_key_uid,
                machine_certificate_uid=data.machine_certificate_uid, association_uid=data.association_uid,
                audience=data.audience, current_fence=FenceView.model_validate(authority.fence),
                integration_uid=op.integration_uid,
                expected_session_uid=proposal.expected_session_uid if proposal else None,
                expected_session_lease_expires_at=proposal.expected_session_lease_expires_at if proposal else None,
                expected_fence=FenceView.model_validate(proposal.expected_fence) if proposal else None,
                proposed_session_uid=proposal.proposed_session_uid if proposal else None,
                proposed_fence=FenceView.model_validate(proposal.proposed_fence) if proposal else None,
                result_session_uid=history.uid if history else None,
                result_fence=FenceView.model_validate(history.fence) if history else None,
                result_lease_expires_at=history.lease_expires_at if history else None,
            )

    def _proof(self, data: SignedSessionInput, proof: VerifiedRuntimeProof, authority: ActiveRuntimeAuthority,
               op: SessionOperation, challenge: RuntimeChallenge, now: datetime, slot: RuntimeSession | None) -> None:
        """Match cryptographic evidence to the still-live, exact stored challenge."""
        historical = data.purpose is RuntimeProofPurpose.OPERATION_RECOVERY and now >= op.recovery_expires_at
        expected_verifier = (slot.current_execution_verifier if slot is not None
                             and data.purpose is RuntimeProofPurpose.SESSION_INSPECT else op.execution_verifier)
        if (data.purpose not in _EVENT or data.purpose is not challenge.purpose
                or data.operation_uid != challenge.operation_uid or op.binding != authority.binding
                or op.integration_uid != data.integration_uid or op.integration_uid != authority.integration_uid
                or challenge.binding != authority.binding or challenge.authority_epoch != data.authority_epoch
                or proof.runtime_uid != data.runtime_uid or proof.key_id != str(data.authentication_key_uid)
                or proof.machine_fingerprint != authority.machine_fingerprint or proof.execution_verifier is None
                or (not historical and (expected_verifier is None
                                        or not compare_digest(proof.execution_verifier, expected_verifier)))
                or challenge.consumed_at is not None or challenge.invalidated_at is not None
                or not challenge.issued_at <= now < challenge.expires_at
                or not authority.certificate_not_before <= now < authority.certificate_not_after
                or proof.created != int(challenge.issued_at.timestamp())
                or proof.expires != int(challenge.expires_at.timestamp())
                or now.timestamp() >= proof.expires
                or challenge.nonce_verifier is None
                or not compare_digest(sha256(decode_256(proof.nonce)).digest(), challenge.nonce_verifier)):
            raise _reject()

    def settle(self, request: SignedSessionInput, proof: VerifiedRuntimeProof,
               *, verified_public_spki: bytes) -> SessionDecisionView:
        """Revalidate relevant locks/time, consume exact proof, and report durable results only."""
        data = SignedSessionInput.model_validate(request)
        context = self._control.read_ready()
        with self._transactions.transaction():
            require_ready_installation(context, self._security.read(lock_for_admission=True))
            preliminary = self._store.operation(data.operation_uid, lock=False)
            approval = None
            if data.purpose is RuntimeProofPurpose.SESSION_REPLACE and preliminary and preliminary.approved_owner_session_uid:
                approval = self._owner_sessions.by_uid(preliminary.approved_owner_session_uid, lock=True)
            self._registry.serialize()
            authority = self._authority(context, data, proof.machine_fingerprint, lock=True)
            op = self._store.operation(data.operation_uid, lock=True)
            challenge = self._store.challenge(data.challenge_uid, lock=True)
            slot = self._store.active_slot(data.runtime_uid)
            history = (self._store.result_session(op.result_session_uid, lock=True)
                       if op is not None and op.result_session_uid is not None else None)
            now = self._store.now()
            if op is None or challenge is None or authority.public_spki != verified_public_spki:
                raise _reject()
            self._proof(data, proof, authority, op, challenge, now, slot)
            if not self._store.consume(challenge.uid, now):
                raise _reject()
            approving_deadline = None
            if (approval is not None and approval.uid == op.approved_owner_session_uid
                    and approval.is_current(now, owner_uid=context.owner_uid, authority_epoch=context.authority_epoch)):
                approving_deadline = op.approval_expires_at
            decision = self._apply(data, proof, authority, op, challenge, slot, history, now, approving_deadline)
            self._record(data, authority.binding, decision)
            return decision

    def _apply(self, data: SignedSessionInput, proof: VerifiedRuntimeProof, current: ActiveRuntimeAuthority,
               op: SessionOperation, challenge: RuntimeChallenge, slot: RuntimeSession | None,
               history: RuntimeSession | None, now: datetime, approval_deadline: datetime | None) -> SessionDecisionView:
        """Apply exactly one signed intent; no silent lease renewal or rebase path."""
        if data.purpose in (RuntimeProofPurpose.OPERATION_RECOVERY, RuntimeProofPurpose.SESSION_INSPECT):
            if data.proposal is not None:
                raise _reject()
            if data.purpose is RuntimeProofPurpose.OPERATION_RECOVERY:
                if now >= op.recovery_expires_at:
                    if data.session_uid is not None or data.session_fence is not None:
                        raise _reject()
                    if op.outcome is None:
                        self._terminal(op.uid, RuntimeOperationOutcome.EXPIRED, now, None)
                    return SessionDecisionView(outcome=None, historical=True)
            elif history is None or slot is None or slot.uid != history.uid or not _current(history,current,now):
                raise _reject()
            if history is None:
                if data.session_uid is not None or data.session_fence is not None:
                    raise _reject()
                if (op.outcome is None and data.purpose is RuntimeProofPurpose.OPERATION_RECOVERY
                        and (now >= op.proposal_expires_at
                             or op.approval_expires_at is not None and now >= op.approval_expires_at)):
                    self._terminal(op.uid, RuntimeOperationOutcome.EXPIRED, now, None)
                    return SessionDecisionView(outcome=RuntimeOperationOutcome.EXPIRED)
                return SessionDecisionView(outcome=op.outcome)
            if (data.session_uid != history.uid or data.session_fence is None
                    or data.session_fence.native_fence() != history.fence):
                raise _reject()
            current_slot = slot is not None and slot.uid == history.uid and _current(history, current, now)
            projection = None
            if current_slot and data.purpose is RuntimeProofPurpose.SESSION_INSPECT and history.integration_uid is not None:
                projection = RuntimeSessionCurrentView(
                    lease_expires_at=history.effective_lease_expires_at, heartbeat_sequence=history.heartbeat_sequence,
                    closed_intent_number=history.closed_intent_number,
                )
            return SessionDecisionView(outcome=op.outcome, session=RuntimeSessionView.from_native(history),
                                       current=current_slot, current_presence=projection)
        if (data.proposal is None or data.proposal.native_proposal() != op.proposal
                or op.original_challenge_uid is None or op.outcome is not None
                or data.session_uid is not None or data.session_fence is not None):
            raise _reject()
        if op.integration_uid != current.integration_uid:
            raise _reject()
        if data.purpose is RuntimeProofPurpose.SESSION_REPLACEMENT_PROPOSAL:
            if (op.mode is not SessionMode.REPLACE or slot is None
                    or slot.uid != op.proposal.expected_session_uid or not _current(slot,current,now)
                    or current.fence != op.proposal.expected_fence or now >= op.proposal_expires_at
                    or not self._store.verify_replacement(op.uid, now)):
                raise _reject()
            return SessionDecisionView(outcome=None, proposal_operation_uid=op.uid,
                                       proposal=SessionProposalView.model_validate(op.proposal))
        if (data.purpose not in _FINAL or _FINAL[data.purpose] is not op.mode
                or op.execution_verifier is None or proof.execution_verifier is None):
            raise _reject()
        if op.mode is SessionMode.REPLACE and (op.verified_at is None or approval_deadline is None):
            raise _reject()
        try:
            created = plan_session(operation_uid=op.uid, stored=op.proposal, echoed=data.proposal.native_proposal(),
                binding=current.binding, stored_binding=op.binding, stored_verifier=op.execution_verifier,
                proof_verifier=proof.execution_verifier, fence=current.fence, current=slot, now=now,
                proof_deadline=challenge.expires_at, proposal_deadline=op.proposal_expires_at,
                mode=op.mode, approval_deadline=approval_deadline)
        except RuntimeSessionConflictError:
            self._terminal(op.uid,RuntimeOperationOutcome.STALE,now,None)
            return SessionDecisionView(outcome=RuntimeOperationOutcome.STALE)
        created = replace(created, integration_uid=op.integration_uid)
        if slot is not None and not self._store.terminate(slot.uid, now,
                                                         "replacement" if op.mode is SessionMode.REPLACE else "expiry"):
            raise RuntimeSessionConflictError()
        if not self._store.advance(data.runtime_uid, op.proposal.expected_fence.counter, created.fence.counter):
            raise RuntimeSessionConflictError()
        self._store.add_session(created)
        self._terminal(op.uid,RuntimeOperationOutcome.COMMITTED,now,created.uid)
        return SessionDecisionView(outcome=RuntimeOperationOutcome.COMMITTED,
                                   session=RuntimeSessionView.from_native(created),current=True)

    def approve(self, operation_uid: UUID, proposal: SessionProposalView, fence: OwnerWriteFence) -> None:
        """Record an exact replacement approval without terminating the live lease."""
        try:
            exact = SessionProposalView.model_validate(proposal).native_proposal()
            context = fence.prepare_final()
            with self._transactions.transaction():
                fence.require_final(context)
                self._registry.serialize()
                op = self._store.operation(operation_uid, lock=True)
                if op is None:
                    raise RuntimeSessionConflictError()
                authority = self._store.authority(op.binding, lock=True)
                slot = self._store.active_slot(op.binding.runtime_uid)
                fence.require_final(context)
                now = self._store.now()
                if (op.mode is not SessionMode.REPLACE or op.outcome is not None or op.verified_at is None
                        or op.proposal != exact or now >= op.proposal_expires_at or authority is None
                        or authority.fence != exact.expected_fence or op.integration_uid != authority.integration_uid
                        or authority.fence.authority_epoch != context.authority_epoch
                        or not authority.certificate_not_before <= now < authority.certificate_not_after
                        or slot is None or slot.uid != exact.expected_session_uid or not _current(slot, authority, now)):
                    raise RuntimeSessionConflictError()
                if not self._store.approve_replacement(
                    op.uid, fence.receipt.principal.session_uid, fence.receipt.grant_uid,
                    min(now+timedelta(minutes=2), op.proposal_expires_at),
                ):
                    raise RuntimeSessionConflictError()
                fence.record_success(op.uid)
        except Exception as exc:
            fence.record_failure(exc)
            raise

    def _terminal(self, uid: UUID, outcome: RuntimeOperationOutcome, now: datetime, result: UUID | None) -> None:
        """Finalize the one receipt and invalidate all still-open challenges atomically."""
        self._store.invalidate_pending(uid, now)
        if not self._store.finish(uid,outcome,now,result):
            raise RuntimeSessionConflictError()

    def _record(self, request: SignedSessionInput, binding: RuntimeBinding, result: SessionDecisionView) -> None:
        """Write verified Runtime attribution in the same transaction as the result."""
        outcome = (AuditOutcome.DENIED if result.outcome in (RuntimeOperationOutcome.STALE, RuntimeOperationOutcome.EXPIRED)
                   else AuditOutcome.SUCCEEDED)
        self._audit.append(AuditEntry(
            uuid4(), _EVENT[request.purpose], AuditActor.RUNTIME, binding.runtime_uid, AuditTarget.RUNTIME_OPERATION,
            request.operation_uid, None, request.operation_uid, outcome,
            AuditReason.STALE_AUTHORITY if outcome is AuditOutcome.DENIED else AuditReason.COMPLETED,
            binding.runtime_uid,binding.machine_uid,binding.authentication_key_uid,binding.machine_certificate_uid,
            binding.association_uid,result.session.uid if result.session else None,
        ))
