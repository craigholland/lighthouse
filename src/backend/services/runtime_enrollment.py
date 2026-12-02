"""Handle the initial enrollment graph with atomic token and proof consumption."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta
from hashlib import sha256
from hmac import compare_digest
from secrets import token_bytes
from uuid import UUID, uuid4

from src.backend.domain.errors.runtime_proof import RuntimeProofError
from src.backend.domain.errors.runtime_session import RuntimeSessionConflictError
from src.backend.domain.machine_certificate import MachineCertificate, MachineCertificateState, MachineLeaf, issuer_serial_digest
from src.backend.domain.errors.registry import RegistryConflictError, RegistryNotFoundError
from src.backend.domain.registry_lifecycle import AssociationCloseReason
from src.backend.domain.runtime_key_transition import RuntimeKeyTransition, TransitionKind, TransitionState
from src.backend.domain.runtime_machine_association import RuntimeMachineAssociation
from src.backend.domain.owner_audit import AuditActor, AuditEntry, AuditEventKind, AuditOutcome, AuditReason, AuditTarget
from src.backend.domain.owner_security import ReadyOwnerControl
from src.backend.domain.runtime_enrollment import EnrollmentAuthorization, EnrollmentCandidate, EnrollmentTarget, RuntimeKeyState
from src.backend.domain.runtime_operation import RuntimeChallenge, RuntimeOperationOutcome, RuntimeProofPurpose
from src.backend.domain.runtime_proof import VerifiedRuntimeProof
from src.backend.services.contracts.owner_audit_repository import OwnerAuditStore
from src.backend.services.contracts.owner_control import OwnerControlReader
from src.backend.services.contracts.owner_security_repository import OwnerSecurityStore
from src.backend.services.contracts.registry_repository import RegistryRepository
from src.backend.services.contracts.runtime_enrollment_store import RuntimeEnrollmentStore
from src.backend.services.contracts.runtime_session_store import RuntimeSessionStore
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.models.runtime_enrollment import (
    CertificateProbe, EnrollmentChallengeView, EnrollmentCredentialView, EnrollmentProofInput,
    EnrollmentResultView, EnrollmentSubmission, EnrollmentTargetInput, MachineCertificateView,
    PrepareTransition, SignedEnrollmentInput, TransitionView,
)
from src.backend.services.models.runtime_sessions import decode_256, encode_256
from src.backend.services.models.runtime_metadata import NetworkRevocationObservation
from src.backend.services.owner_admission import require_ready_installation
from src.backend.services.owner_write_fence import OwnerSessionFence, OwnerWriteFence


def _reject() -> RuntimeProofError:
    """Build a uniform proof denial without credential or target details."""
    return RuntimeProofError("Runtime proof rejected")


def _certificate_view(cert: MachineCertificate) -> MachineCertificateView:
    """Return only immutable public identity and distinct authority/observation facts."""
    return MachineCertificateView.from_certificate(cert)


def _candidate_view(candidate: EnrollmentCandidate, association_uid: UUID | None,
                    transition_state: TransitionState | None = None) -> EnrollmentResultView:
    """Return only public result data; a candidate does not imply activation."""
    b = candidate.binding
    return EnrollmentResultView(runtime_uid=b.runtime_uid,machine_uid=b.machine_uid,
        machine_certificate_uid=b.machine_certificate_uid,association_uid=association_uid,
        transition_uid=candidate.transition_uid,transition_state=transition_state,
        operation_uid=candidate.operation_uid,authentication_key_uid=b.authentication_key_uid,
        fingerprint=candidate.fingerprint,state=candidate.state,outcome=candidate.outcome)


class RuntimeEnrollment:
    """Use the inherited Owner gate, exact Machine certificate and current Registry graph."""

    def __init__(self, store: RuntimeEnrollmentStore, proofs: RuntimeSessionStore, registry: RegistryRepository,
                 security: OwnerSecurityStore, control: OwnerControlReader, audit: OwnerAuditStore,
                 transactions: TransactionManager) -> None:
        """Use request-local stores sharing one SQLAlchemy transaction graph."""
        self._store, self._proofs, self._registry = store, proofs, registry
        self._security, self._control, self._audit, self._transactions = security, control, audit, transactions

    @contextmanager
    def _scope(self) -> Iterator[ReadyOwnerControl]:
        """Check fresh protected context before SQL, then serialize under the installation lock."""
        context = self._control.read_ready()
        with self._transactions.transaction():
            require_ready_installation(context,self._security.read(lock_for_admission=True))
            self._registry.serialize()
            yield context

    @staticmethod
    def _expected(context: ReadyOwnerControl, epoch: int, audience: str) -> None:
        """Require the whole canonical installation audience, not only a copied epoch."""
        if epoch != context.authority_epoch or audience != f"urn:lighthouse:installation:{context.installation_uid}:runtime:v1":
            raise _reject()

    def _certificate(self, uid: UUID, context: ReadyOwnerControl, *, lock: bool) -> MachineCertificate:
        """Require the exact epoch and reject permanent public trust retirements."""
        cert = self._store.certificate(uid,lock=lock)
        if (cert is None or cert.authority_epoch != context.authority_epoch
                or self._store.fingerprint_retired("machine_certificate",cert.leaf.fingerprint)):
            raise _reject()
        return cert

    @staticmethod
    def _cert_current(cert: MachineCertificate, machine_uid: UUID, fp: str, now: datetime) -> None:
        """Allow enrollment only with the expected current active leaf on the exact Machine."""
        if (cert.machine_uid != machine_uid or cert.leaf.fingerprint != fp or cert.state is not MachineCertificateState.ACTIVE
                or not cert.leaf.not_before <= now < cert.leaf.not_after):
            raise _reject()

    def register(self, machine_uid: UUID, leaf: MachineLeaf, fence: OwnerWriteFence) -> MachineCertificateView:
        """Register verified public X.509 evidence without active application admission."""
        try:
            context = fence.prepare_final()
            with self._transactions.transaction():
                fence.require_final(context)
                self._registry.serialize()
                if not self._store.machine_active(machine_uid):
                    raise RuntimeSessionConflictError()
                fence.require_final(context)
                now = self._proofs.now()
                cutoff = self._store.certificate_generation_cutoff(context.authority_epoch)
                if (not leaf.not_before <= now < leaf.not_after
                        or cutoff is not None and leaf.not_before < cutoff
                        or self._store.fingerprint_retired("machine_certificate",leaf.fingerprint)
                        or self._store.fingerprint_retired("machine_public_key",leaf.public_key_fingerprint)
                        or self._store.fingerprint_retired("machine_issuer_serial",
                            issuer_serial_digest(leaf.issuer_fingerprint,leaf.serial))):
                    raise RuntimeSessionConflictError()
                cert = MachineCertificate(uuid4(),machine_uid,leaf,context.authority_epoch,
                                          MachineCertificateState.REGISTERED,now)
                self._store.add_certificate(cert)
                result = _certificate_view(cert)
                fence.record_success(cert.uid)
                return result
        except Exception as exc:
            fence.record_failure(exc)
            raise

    def observe(self, probe: CertificateProbe, fingerprint: str) -> MachineCertificateView:
        """Observe the exact pending leaf only through authenticated Caddy traffic."""
        data = CertificateProbe.model_validate(probe)
        with self._scope() as ctx:
            cert = self._certificate(data.machine_certificate_uid,ctx,lock=True)
            if not self._store.machine_active(cert.machine_uid):
                raise _reject()
            now = self._proofs.now()
            if (cert.state is not MachineCertificateState.REGISTERED or cert.leaf.fingerprint != fingerprint
                    or not cert.leaf.not_before <= now < cert.leaf.not_after
                    or not self._store.observe_certificate(cert.uid,now)):
                raise _reject()
            # Repeated requests refresh the observation; audit first observation
            # and at most once per minute per registered leaf.
            if cert.observed_at is None or now-cert.observed_at >= timedelta(minutes=1):
                self._audit.append(AuditEntry(uuid4(),AuditEventKind.MACHINE_CERTIFICATE_OBSERVE,AuditActor.MACHINE,
                    cert.machine_uid,AuditTarget.MACHINE_CERTIFICATE,cert.uid,None,uuid4(),AuditOutcome.SUCCEEDED,
                    AuditReason.COMPLETED,machine_uid=cert.machine_uid,machine_certificate_uid=cert.uid))
            return _certificate_view(replace(cert,observed_at=now))

    def activate(self, certificate_uid: UUID, fence: OwnerWriteFence) -> MachineCertificateView:
        """Activate exactly one recently observed pending leaf without network edits."""
        try:
            context = fence.prepare_final()
            with self._transactions.transaction():
                fence.require_final(context)
                self._registry.serialize()
                cert = self._certificate(certificate_uid,context,lock=True)
                if not self._store.machine_active(cert.machine_uid):
                    raise RuntimeSessionConflictError()
                fence.require_final(context)
                now = self._proofs.now()
                if (cert.observed_at is None or not timedelta(0) <= now-cert.observed_at < timedelta(minutes=5)
                        or not cert.leaf.not_before <= now < cert.leaf.not_after
                        or not self._store.activate_certificate(cert.uid,now)):
                    raise RuntimeSessionConflictError()
                result = _certificate_view(replace(cert,state=MachineCertificateState.ACTIVE,activated_at=now))
                fence.record_success(cert.uid)
                return result
        except Exception as exc:
            fence.record_failure(exc)
            raise

    def issue(self, request: EnrollmentTargetInput, fence: OwnerWriteFence) -> EnrollmentCredentialView:
        """Return one clear credential at issuance only; persist its verifier atomically."""
        try:
            data = EnrollmentTargetInput.model_validate(request)
            target = data.native_target()
            context = fence.prepare_final()
            with self._transactions.transaction():
                fence.require_final(context)
                self._registry.serialize()
                cert = self._certificate(target.machine_certificate_uid,context,lock=True)
                if not self._store.target_available(target,pending=True,lock=True):
                    raise RuntimeSessionConflictError()
                fence.require_final(context)
                now = self._proofs.now()
                self._cert_current(cert,target.machine_uid,cert.leaf.fingerprint,now)
                self._store.retire_expired(target.runtime_uid,now)
                if self._store.has_unfinished(target.runtime_uid) or self._store.open_transition(target.runtime_uid):
                    raise RuntimeSessionConflictError()
                raw = token_bytes(32)
                expiry = now+timedelta(minutes=15)
                auth = EnrollmentAuthorization(uuid4(),target,fence.receipt.operation.uid,context.authority_epoch,
                                               sha256(raw).digest(),now,expiry)
                self._store.add_authorization(auth)
                result = EnrollmentCredentialView(**data.model_dump(),uid=auth.uid,expires_at=expiry,credential=encode_256(raw))
                fence.record_success(auth.uid)
                return result
        except Exception as exc:
            fence.record_failure(exc)
            raise

    def revoke(self, uid: UUID, fence: OwnerWriteFence) -> None:
        """Revoke the exact permit without changing completed Runtime authority."""
        try:
            context = fence.prepare_final()
            with self._transactions.transaction():
                fence.require_final(context)
                self._registry.serialize()
                auth = self._store.authorization(uid,lock=True)
                fence.require_final(context)
                now = self._proofs.now()
                if auth is None or auth.authority_epoch != context.authority_epoch:
                    raise RuntimeSessionConflictError()
                ended = (self._store.end_transition(auth.transition_uid,TransitionState.CANCELLED,now)
                         if auth.transition_uid else self._store.revoke_authorization(uid,now))
                if not ended:
                    raise RuntimeSessionConflictError()
                fence.record_success(uid)
        except Exception as exc:
            fence.record_failure(exc)
            raise

    def upload(self, request: EnrollmentSubmission, public_spki: bytes, fingerprint: str) -> EnrollmentResultView:
        """Consume a one-time grant and atomically append a non-authoritative candidate."""
        data = EnrollmentSubmission.model_validate(request)
        presented = sha256(decode_256(data.credential)).digest()
        target = data.native_target()
        keyfp = sha256(public_spki).hexdigest()
        if data.spki_bytes() != public_spki:
            raise _reject()
        with self._scope() as ctx:
            self._expected(ctx,data.authority_epoch,data.audience)
            auth = self._store.authorization(data.authorization_uid,lock=True)
            cert = self._certificate(target.machine_certificate_uid,ctx,lock=True)
            if (auth is None or auth.authority_epoch != ctx.authority_epoch or auth.target != target
                    or auth.transition_uid != data.transition_uid or not compare_digest(auth.verifier,presented)
                    or self._store.candidate(data.operation_uid,lock=True) is not None
                    or self._store.fingerprint_retired("runtime_key",keyfp)):
                raise _reject()
            transition = None
            if data.transition_uid is not None:
                transition = self._candidate_transition(data.transition_uid,target,ctx,lock=True)
                if transition.state is not TransitionState.PREPARED or transition.candidate_key_uid is not None:
                    raise _reject()
            elif not self._store.target_available(target,pending=True,lock=True):
                raise _reject()
            now = self._proofs.now()
            self._cert_current(cert,target.machine_uid,fingerprint,now)
            if not self._store.consume_authorization(auth.uid,now):
                raise _reject()
            # The SQL association of an enrollment operation is always a destination.
            # A transition binds source separately on its immutable intent, not on this slot.
            bound = replace(target,association_uid=None) if transition else target
            item = EnrollmentCandidate(data.operation_uid,auth.uid,bound.bind_key(uuid4()),ctx.authority_epoch,
                public_spki,keyfp,now,auth.expires_at,now+timedelta(hours=24),transition_uid=data.transition_uid)
            self._store.add_candidate(item)
            if transition and not self._store.set_transition_candidate(
                transition.uid,item.binding.authentication_key_uid,now,
            ):
                raise RuntimeSessionConflictError()
            self._record(item,AuditEventKind.ENROLLMENT_USE,verified=False)
            return _candidate_view(item,target.association_uid,transition.state if transition else None)

    def _bound_candidate(self, data: EnrollmentProofInput, fingerprint: str, context: ReadyOwnerControl,
                         *, lock: bool) -> tuple[EnrollmentCandidate, MachineCertificate, RuntimeKeyTransition | None]:
        """Resolve the same candidate, exact authority graph and current certificate."""
        self._expected(context,data.authority_epoch,data.audience)
        item = self._store.candidate(data.operation_uid,lock=lock)
        target = data.native_target()
        cert = self._certificate(target.machine_certificate_uid,context,lock=lock)
        if (item is None or item.authority_epoch != context.authority_epoch or item.fingerprint != data.fingerprint
                or item.transition_uid != data.transition_uid or item.state is RuntimeKeyState.REVOKED
                or self._store.fingerprint_retired("runtime_key",item.fingerprint)):
            raise _reject()
        key = item.binding.authentication_key_uid
        transition = None
        if item.transition_uid:
            transition = self._candidate_transition(item.transition_uid,target,context,lock=lock)
            if (transition.candidate_key_uid != key
                    or item.binding != replace(target,association_uid=None).bind_key(key)
                    or data.purpose is RuntimeProofPurpose.ENROLLMENT_COMPLETE):
                raise _reject()
            if data.purpose is RuntimeProofPurpose.TRANSITION_PROOF and (
                transition.state is not TransitionState.PREPARED or item.state is not RuntimeKeyState.CANDIDATE
            ):
                raise _reject()
        elif (data.purpose is RuntimeProofPurpose.TRANSITION_PROOF
                or item.binding != target.bind_key(key)
                or not self._store.target_available(target,pending=item.state is RuntimeKeyState.CANDIDATE,lock=lock)
                or data.purpose is RuntimeProofPurpose.ENROLLMENT_COMPLETE and (
                    item.state is not RuntimeKeyState.CANDIDATE or item.outcome is not None)):
            raise _reject()
        if cert.leaf.fingerprint != fingerprint:
            raise _reject()
        return item,cert,transition

    def public_key(self, data: SignedEnrollmentInput, fingerprint: str) -> bytes:
        """Resolve only public proof material; the caller verifies outside SQL."""
        context = self._control.read_ready()
        with self._transactions.transaction(read_only=True):
            require_ready_installation(context,self._security.read())
            item,cert,_ = self._bound_candidate(data,fingerprint,context,lock=False)
            self._cert_current(cert,data.machine_uid,fingerprint,self._proofs.now())
            return item.public_spki

    def challenge(self, request: EnrollmentProofInput, fingerprint: str) -> EnrollmentChallengeView:
        """Issue a fresh proof for the original operation and candidate fingerprint."""
        data = EnrollmentProofInput.model_validate(request)
        with self._scope() as ctx:
            item,cert,_ = self._bound_candidate(data,fingerprint,ctx,lock=True)
            now = self._proofs.now()
            self._cert_current(cert,data.machine_uid,fingerprint,now)
            cap = item.recovery_expires_at if data.purpose is RuntimeProofPurpose.OPERATION_RECOVERY else item.proof_expires_at
            expires = min(now+timedelta(seconds=60),cert.leaf.not_after)
            if data.purpose is not RuntimeProofPurpose.OPERATION_RECOVERY or now < cap:
                expires = min(expires,cap)
            if int(now.timestamp()) >= int(expires.timestamp()) or any(
                a>=b for a,b in zip(self._proofs.challenge_counts(item.binding,now),(30,120,4,256),strict=True)
            ):
                raise _reject()
            raw = token_bytes(32)
            saved = RuntimeChallenge(uuid4(),item.operation_uid,item.binding,ctx.authority_epoch,data.purpose,
                                     sha256(raw).digest(),now,expires)
            self._proofs.add_challenge(saved)
            if data.purpose is not RuntimeProofPurpose.OPERATION_RECOVERY and item.original_challenge_uid is None:
                if not self._proofs.mark_initial_challenge(item.operation_uid,saved.uid):
                    raise RuntimeSessionConflictError()
            return EnrollmentChallengeView(**data.model_dump(),challenge_uid=saved.uid,nonce=encode_256(raw),
                                           issued_at=int(now.timestamp()),expires_at=int(expires.timestamp()))

    def settle(self, request: SignedEnrollmentInput, proof: VerifiedRuntimeProof, *, verified_spki: bytes) -> EnrollmentResultView | None:
        """Consume the exact proof, then either recover or activate within one write scope."""
        data = SignedEnrollmentInput.model_validate(request)
        with self._scope() as ctx:
            item,cert,transition = self._bound_candidate(data,proof.machine_fingerprint,ctx,lock=True)
            original = self._store.authorization(item.authorization_uid,lock=True)
            ch = self._proofs.challenge(data.challenge_uid,lock=True)
            now = self._proofs.now()
            self._cert_current(cert,data.machine_uid,proof.machine_fingerprint,now)
            if (original is None or original.revoked_at is not None or original.consumed_at is None
                    or original.transition_uid != item.transition_uid or original.target != data.native_target()
                    or ch is None or ch.operation_uid != item.operation_uid or ch.binding != item.binding
                    or ch.authority_epoch != ctx.authority_epoch or ch.purpose is not data.purpose
                    or proof.runtime_uid != data.runtime_uid or proof.key_id not in (item.fingerprint,str(item.binding.authentication_key_uid))
                    or proof.execution_verifier is not None or verified_spki != item.public_spki
                    or proof.created != int(ch.issued_at.timestamp()) or proof.expires != int(ch.expires_at.timestamp())
                    or now.timestamp() >= proof.expires
                    or ch.nonce_verifier is None
                    or not compare_digest(sha256(decode_256(proof.nonce)).digest(),ch.nonce_verifier)
                    or not self._proofs.consume(ch.uid,now)):
                raise _reject()
            if data.purpose is RuntimeProofPurpose.OPERATION_RECOVERY:
                self._record(item,AuditEventKind.RUNTIME_RESULT_RECOVER,verified=True)
                if now >= item.recovery_expires_at:
                    return None
                return _candidate_view(item,data.association_uid,transition.state if transition else None)
            if (item.transition_uid is not None
                    and data.purpose is RuntimeProofPurpose.TRANSITION_PROOF):
                if (now >= min(original.expires_at,item.proof_expires_at)
                        or not self._store.prove_transition(item.transition_uid,item.binding.authentication_key_uid,now)):
                    raise RuntimeSessionConflictError()
                self._proofs.invalidate_pending(item.operation_uid,now)
                self._record(item,AuditEventKind.RUNTIME_KEY_TRANSITION,verified=True)
                return _candidate_view(item,data.association_uid,TransitionState.PROVEN)
            if now >= min(original.expires_at,item.proof_expires_at) or not self._store.activate_candidate(item,now):
                raise RuntimeSessionConflictError()
            self._proofs.invalidate_pending(item.operation_uid,now)
            if not self._proofs.finish(item.operation_uid,RuntimeOperationOutcome.COMMITTED,now,None):
                raise RuntimeSessionConflictError()
            activated = replace(item,state=RuntimeKeyState.ACTIVE,outcome=RuntimeOperationOutcome.COMMITTED)
            self._record(activated,AuditEventKind.ENROLLMENT_ACTIVATE,verified=True)
            return _candidate_view(activated,data.association_uid)

    def _record(self, item: EnrollmentCandidate, kind: AuditEventKind, *, verified: bool) -> None:
        """Record the authenticated actor, never attribute an upload to an unproven Runtime."""
        b = item.binding
        actor = AuditActor.RUNTIME if verified else AuditActor.MACHINE
        self._audit.append(AuditEntry(uuid4(),kind,actor,b.runtime_uid if verified else b.machine_uid,
            AuditTarget.RUNTIME_OPERATION,item.operation_uid,None,item.operation_uid,AuditOutcome.SUCCEEDED,
            AuditReason.COMPLETED,b.runtime_uid,b.machine_uid,b.authentication_key_uid,
            b.machine_certificate_uid,b.association_uid))

    def confirm_network_revocation(self, uid: UUID, evidence: NetworkRevocationObservation,
                                   fence: OwnerWriteFence) -> MachineCertificateView:
        """Record the Owner's external negative probe, never reload or inspect Caddy."""
        try:
            data = NetworkRevocationObservation.model_validate(evidence)
            context = fence.prepare_final()
            with self._transactions.transaction():
                fence.require_final(context)
                self._registry.serialize()
                row = self._store.certificate(uid,lock=True)
                fence.require_final(context)
                now = self._proofs.now()
                if (row is None or row.revoked_at is None or row.leaf.fingerprint!=data.fingerprint
                        or not max(now-timedelta(minutes=15),row.revoked_at)<=data.observed_at<=now
                        or not self._store.confirm_network_revocation(uid,data.observed_at)):
                    raise RuntimeSessionConflictError()
                result = _certificate_view(replace(row,network_revocation_observed_at=data.observed_at))
                fence.record_success(uid)
                return result
        except Exception as exc:
            fence.record_failure(exc)
            raise

    def revoke_public_authority(
        self, uid: UUID, *, machine_certificate: bool, fence: OwnerWriteFence,
    ) -> None:
        """Retire an exact credential through fresh Owner authority, never the network trust store."""
        try:
            context = fence.prepare_final()
            with self._transactions.transaction():
                fence.require_final(context)
                self._registry.serialize()
                fence.require_final(context)
                action = (self._registry.revoke_machine_certificate if machine_certificate
                          else self._registry.revoke_runtime_key)
                if not action(uid, context.authority_epoch):
                    raise RuntimeSessionConflictError()
                # A row wait inside the cascade cannot extend the Owner grant.
                fence.require_final(context)
                fence.record_success(uid)
        except Exception as exc:
            fence.record_failure(exc)
            raise

    def _candidate_transition(self, uid: UUID, target: EnrollmentTarget, context: ReadyOwnerControl,
                              *, lock: bool) -> RuntimeKeyTransition:
        """Bind proof to the immutable source and destination instead of an open destination slot."""
        item = self._store.transition(uid,lock=lock)
        if (item is None or item.authority_epoch != context.authority_epoch or item.runtime_uid != target.runtime_uid
                or item.machine_uid != target.machine_uid or item.machine_certificate_uid != target.machine_certificate_uid
                or item.source.association_uid != target.association_uid):
            raise _reject()
        if item.state in (TransitionState.PREPARED,TransitionState.PROVEN):
            if not self._store.source_matches(item,lock=lock):
                raise _reject()
        elif (item.state is not TransitionState.ACTIVATED or item.result_association_uid is None
                or not self._store.target_available(
                    replace(target,association_uid=item.result_association_uid),pending=False,lock=lock,
                )):
            raise _reject()
        return item

    def prepare_transition(self, request: PrepareTransition, fence: OwnerWriteFence) -> EnrollmentCredentialView:
        """Plan rotation or migration, and return a one-use destination credential only once."""
        try:
            data = PrepareTransition.model_validate(request)
            context = fence.prepare_final()
            with self._transactions.transaction():
                fence.require_final(context)
                self._registry.serialize()
                cert = self._certificate(data.machine_certificate_uid,context,lock=True)
                old = self._store.open_transition(data.runtime_uid)
                prior = self._store.transition(old,lock=True) if old else None
                now = self._proofs.now()
                if prior and (now < prior.expires_at or not self._store.end_transition(
                    prior.uid,TransitionState.EXPIRED,now,
                )):
                    raise RuntimeSessionConflictError()
                self._store.retire_expired(data.runtime_uid,now)
                if self._store.has_unfinished(data.runtime_uid):
                    raise RuntimeSessionConflictError()
                uid = uuid4()
                item = RuntimeKeyTransition(uid,data.runtime_uid,data.source(),data.machine_uid,
                    data.machine_certificate_uid,context.authority_epoch,data.kind,data.reason,now,now+timedelta(minutes=15))
                if not self._store.source_matches(item,lock=True):
                    raise RuntimeSessionConflictError()
                fence.require_final(context)
                now = self._proofs.now()
                self._cert_current(cert,data.machine_uid,cert.leaf.fingerprint,now)
                item = replace(item,created_at=now,expires_at=min(now+timedelta(minutes=15),cert.leaf.not_after))
                self._store.add_transition(item)
                token = token_bytes(32)
                auth = EnrollmentAuthorization(uuid4(),EnrollmentTarget(
                    item.runtime_uid,item.machine_uid,item.machine_certificate_uid,item.source.association_uid,
                ),fence.receipt.operation.uid,context.authority_epoch,sha256(token).digest(),now,item.expires_at,
                    transition_uid=item.uid)
                self._store.add_authorization(auth)
                result = EnrollmentCredentialView(uid=auth.uid,runtime_uid=item.runtime_uid,machine_uid=item.machine_uid,
                    machine_certificate_uid=item.machine_certificate_uid,association_uid=item.source.association_uid,
                    transition_uid=item.uid,expires_at=auth.expires_at,credential=encode_256(token))
                fence.record_success(item.uid)
                return result
        except Exception as exc:
            fence.record_failure(exc)
            raise

    def change_transition(self, uid: UUID, *, activate: bool, fence: OwnerWriteFence) -> TransitionView:
        """Finish the exact transition or retire an uncommitted candidate with its history."""
        try:
            context = fence.prepare_final()
            with self._transactions.transaction():
                fence.require_final(context)
                self._registry.serialize()
                item = self._store.transition(uid,lock=True)
                if item is None or item.authority_epoch != context.authority_epoch or item.finished_at is not None:
                    raise RuntimeSessionConflictError()
                if activate:
                    result = self._activate_transition(item,context,fence)
                else:
                    fence.require_final(context)
                    now = self._proofs.now()
                    state = TransitionState.EXPIRED if now >= item.expires_at else TransitionState.CANCELLED
                    if not self._store.end_transition(uid,state,now):
                        raise RuntimeSessionConflictError()
                    result = replace(item,state=state,finished_at=now)
                fence.require_final(context)
                view = TransitionView.from_transition(result)
                fence.record_success(uid)
                return view
        except Exception as exc:
            fence.record_failure(exc)
            raise

    def _activate_transition(self, item: RuntimeKeyTransition, context: ReadyOwnerControl,
                             fence: OwnerWriteFence) -> RuntimeKeyTransition:
        """Revalidate all original authority; replace it before activating the proven candidate."""
        if (item.state is not TransitionState.PROVEN or item.candidate_key_uid is None
                or not self._store.source_matches(item,lock=True)):
            raise RuntimeSessionConflictError()
        cert = self._certificate(item.machine_certificate_uid,context,lock=True)
        old = self._registry.open_for_runtime(item.runtime_uid)
        if (old.uid if old else None) != (item.source.association_uid if item.source.association_open else None):
            raise RegistryConflictError()
        fence.require_final(context)
        now = self._proofs.now()
        if now >= item.expires_at:
            if not self._store.end_transition(item.uid,TransitionState.EXPIRED,now):
                raise RuntimeSessionConflictError()
            return replace(item,state=TransitionState.EXPIRED,finished_at=now)
        self._cert_current(cert,item.machine_uid,cert.leaf.fingerprint,now)
        self._store.transfer_authority(item,now)
        if item.kind is TransitionKind.ROTATE and old is not None:
            result = old.uid
        else:
            instant = max(old.started_at,now) if old else now
            if old:
                self._registry.close_association(old.uid,instant,AssociationCloseReason.REASSIGNED)
            result = uuid4()
            self._registry.add_association(RuntimeMachineAssociation(result,item.runtime_uid,item.machine_uid,instant))
        if not self._store.finish_transition(item,result,now):
            raise RuntimeSessionConflictError()
        return replace(item,state=TransitionState.ACTIVATED,finished_at=now,result_association_uid=result)


    def read_transition(self, uid: UUID, fence: OwnerSessionFence) -> TransitionView:
        """Read the original receipt under current Owner authority without extending idle time."""
        context = fence.prepare_final()
        with self._transactions.transaction(read_only=True):
            fence.authority.require_in_scope(context,fence.digest,lock=False)
            item = self._store.transition(uid,lock=False)
            if item is None:
                raise RegistryNotFoundError()
            return TransitionView.from_transition(item)
