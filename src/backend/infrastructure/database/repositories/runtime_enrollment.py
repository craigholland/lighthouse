"""Map Runtime enrollment, transitions and public Machine certificates to PostgreSQL."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import exists, insert, select, update
from sqlalchemy.orm import Session

from src.backend.domain.machine_certificate import MachineCertificate, MachineCertificateState, MachineLeaf
from src.backend.domain.runtime_enrollment import (
    EnrollmentAuthorization, EnrollmentCandidate, EnrollmentTarget, RuntimeKeyState,
)
from src.backend.domain.runtime_key_transition import (
    RuntimeKeyTransition, SourceKeyState, TransitionKind, TransitionSource, TransitionState,
)
from src.backend.domain.runtime_operation import RuntimeOperationOutcome
from src.backend.domain.runtime_session import RuntimeBinding
from src.backend.infrastructure.database.models.registry_records import AgentRecord, AssociationRecord, MachineRecord, RuntimeRecord
from src.backend.infrastructure.database.models.runtime_authority_records import (
    EnrollmentAuthorizationRecord as Authorization, MachineCertificateRecord as Certificate,
    RuntimeAuthenticationChallengeRecord as Challenge, RuntimeAuthenticationKeyRecord as Key,
    RuntimeAuthenticationOperationRecord as Operation, RuntimeCredentialRetirementRecord as Retirement,
    RuntimeKeyTransitionRecord as Transition, RuntimeRecoveryRecord as Recovery, RuntimeSessionRecord as RuntimeSession,
)
from src.backend.infrastructure.database.repositories._operations import operation


class SqlRuntimeEnrollmentStore:
    """Participate in the caller's serialized transaction and do not commit."""

    def __init__(self, session: Session) -> None:
        """Use the same worker-local Session as the installation gate and audit."""
        self._db = session

    def machine_active(self, uid: UUID) -> bool:
        """Lock the exact Machine before admitting or changing its certificate."""
        with operation(self._db):
            return self._db.scalar(select(MachineRecord.status).where(MachineRecord.uid == uid).with_for_update()) == "active"

    def _cert(self, predicate, *, lock: bool) -> MachineCertificate | None:
        """Return public mutable state and immutable leaf identity as native values."""
        query = select(Certificate).where(predicate)
        if lock:
            query = query.with_for_update().execution_options(populate_existing=True)
        with operation(self._db):
            row = self._db.scalars(query).one_or_none()
            if row is None:
                return None
            leaf = MachineLeaf(row.fingerprint,row.issuer_fingerprint,row.public_key_fingerprint,
                               row.serial,row.not_before,row.not_after)
            return MachineCertificate(row.uid,row.machine_uid,leaf,row.authority_epoch,MachineCertificateState(row.state),
                                      row.registered_at,row.observed_at,row.activated_at,row.revoked_at,
                                      row.network_revocation_observed_at)

    def certificate(self, uid: UUID, *, lock: bool) -> MachineCertificate | None:
        """Get only this certificate, never select another current leaf."""
        return self._cert(Certificate.uid == uid, lock=lock)

    def certificate_for_fingerprint(self, fingerprint: str) -> MachineCertificate | None:
        """Match the exact public leaf derived from the authenticated connection."""
        return self._cert(Certificate.fingerprint == fingerprint, lock=True)

    def add_certificate(self, value: MachineCertificate) -> None:
        """Append verified public metadata as registered, not active."""
        leaf = value.leaf
        with operation(self._db):
            self._db.execute(insert(Certificate).values(
                uid=value.uid,machine_uid=value.machine_uid,fingerprint=leaf.fingerprint,
                issuer_fingerprint=leaf.issuer_fingerprint,public_key_fingerprint=leaf.public_key_fingerprint,
                serial=leaf.serial,not_before=leaf.not_before,not_after=leaf.not_after,
                registered_at=value.registered_at,authority_epoch=value.authority_epoch,state="registered",
            ))

    def observe_certificate(self, uid: UUID, now: datetime) -> bool:
        """Record another recent observation only for a pending registration."""
        with operation(self._db):
            return self._db.scalar(update(Certificate).where(
                Certificate.uid == uid,Certificate.state == "registered",
            ).values(observed_at=now).returning(Certificate.uid)) is not None

    def activate_certificate(self, uid: UUID, now: datetime) -> bool:
        """Mark the exact currently registered leaf active, retaining its observation."""
        with operation(self._db):
            return self._db.scalar(update(Certificate).where(
                Certificate.uid == uid,Certificate.state == "registered",
                Certificate.observed_at.is_not(None),
            ).values(state="active",activated_at=now).returning(Certificate.uid)) is not None

    def certificate_generation_cutoff(self, epoch: int) -> datetime | None:
        """Return the measured exceptional recovery cutoff for this generation."""
        with operation(self._db):
            return self._db.scalar(select(Recovery.recovered_at).where(Recovery.authority_epoch==epoch))

    def confirm_network_revocation(self, uid: UUID, observed_at: datetime) -> bool:
        """Write a single recorded negative probe without changing certificate authority."""
        with operation(self._db):
            return self._db.scalar(update(Certificate).where(Certificate.uid==uid,Certificate.state=="revoked",
                Certificate.revoked_at<=observed_at,Certificate.network_revocation_observed_at.is_(None),
            ).values(network_revocation_observed_at=observed_at).returning(Certificate.uid)) is not None

    def fingerprint_retired(self, kind: str, fingerprint: str) -> bool:
        """Deny cumulative public trust identities preserved outside the restored database."""
        with operation(self._db):
            return bool(self._db.scalar(select(exists().where(Retirement.kind == kind,
                                                              Retirement.fingerprint == fingerprint))))

    def target_available(self, target: EnrollmentTarget, *, pending: bool, lock: bool) -> bool:
        """Check pending/active Runtime status under the exact open association."""
        r,a,j,m = RuntimeRecord,AgentRecord,AssociationRecord,MachineRecord
        query = (select(r.uid).select_from(r).join(a,a.uid == r.agent_uid)
                 .join(j,j.runtime_uid == r.uid).join(m,m.uid == j.machine_uid)
                 .where(r.uid == target.runtime_uid,j.uid == target.association_uid,m.uid == target.machine_uid,
                        j.ended_at.is_(None),a.status == "active",m.status == "active",
                        r.status == ("pending_enrollment" if pending else "active")))
        with operation(self._db):
            return self._db.scalar(query.with_for_update(of=(r,a,j,m)) if lock else query) is not None

    def authorization(self, uid: UUID, *, lock: bool) -> EnrollmentAuthorization | None:
        """Read one precisely bound grant with only its hash verifier."""
        query = select(Authorization).where(Authorization.uid == uid)
        with operation(self._db):
            r = self._db.scalars(query.with_for_update().execution_options(populate_existing=True)
                                 if lock else query).one_or_none()
            if r is None:
                return None
            target = EnrollmentTarget(r.runtime_uid,r.machine_uid,r.machine_certificate_uid,r.association_uid)
            return EnrollmentAuthorization(r.uid,target,r.owner_operation_uid,r.authority_epoch,r.verifier,
                                           r.issued_at,r.expires_at,r.consumed_at,r.revoked_at,r.transition_uid)

    def add_authorization(self, value: EnrollmentAuthorization) -> None:
        """Append the exact authorization; its plaintext never reaches SQL."""
        t = value.target
        with operation(self._db):
            self._db.execute(insert(Authorization).values(
                uid=value.uid,runtime_uid=t.runtime_uid,machine_uid=t.machine_uid,
                machine_certificate_uid=t.machine_certificate_uid,association_uid=t.association_uid,
                owner_operation_uid=value.owner_operation_uid,authority_epoch=value.authority_epoch,
                verifier=value.verifier,issued_at=value.issued_at,expires_at=value.expires_at,
                transition_uid=value.transition_uid,purpose="transition" if value.transition_uid else "initial",
            ))

    def retire_expired(self, runtime_uid: UUID, now: datetime) -> None:
        """End expired pending attempts, their active challenges and candidate keys."""
        with operation(self._db):
            self._db.execute(update(Authorization).where(
                Authorization.runtime_uid == runtime_uid,Authorization.purpose == "initial",
                Authorization.consumed_at.is_(None),Authorization.revoked_at.is_(None),
                Authorization.expires_at <= now,
            ).values(revoked_at=now))
            ended = self._db.execute(update(Operation).where(
                Operation.runtime_uid == runtime_uid,Operation.purpose == "enrollment",
                Operation.outcome.is_(None),Operation.proposal_expires_at <= now,
            ).values(outcome="expired",resolved_at=now).returning(Operation.uid,Operation.authentication_key_uid)).all()
            for op_uid,key_uid in ended:
                self._db.execute(update(Challenge).where(
                    Challenge.operation_uid == op_uid,Challenge.consumed_at.is_(None),
                    Challenge.invalidated_at.is_(None),
                ).values(invalidated_at=now))
                self._db.execute(update(Key).where(Key.uid == key_uid,Key.state == "candidate")
                                 .values(state="revoked",revoked_at=now))

    def has_unfinished(self, runtime_uid: UUID) -> bool:
        """Prevent a second grant before consumption, revocation or terminal expiry."""
        with operation(self._db):
            return bool(self._db.scalar(select(
                exists().where(Authorization.runtime_uid == runtime_uid,Authorization.purpose == "initial",
                               Authorization.consumed_at.is_(None),Authorization.revoked_at.is_(None))
                | exists().where(Operation.runtime_uid == runtime_uid,Operation.purpose == "enrollment",
                                 Operation.outcome.is_(None))
            )))

    def consume_authorization(self, uid: UUID, now: datetime) -> bool:
        """One CAS, never reactivate revoked or already-used grant material."""
        with operation(self._db):
            return self._db.scalar(update(Authorization).where(
                Authorization.uid == uid,
                Authorization.issued_at <= now,Authorization.expires_at > now,
                Authorization.consumed_at.is_(None),Authorization.revoked_at.is_(None),
            ).values(consumed_at=now).returning(Authorization.uid)) is not None

    def revoke_authorization(self, uid: UUID, now: datetime) -> bool:
        """End the pending authorization, operation, challenge and candidate in one scope."""
        with operation(self._db):
            if self._db.scalar(select(exists().where(
                Operation.authorization_uid == uid, Operation.outcome == "committed",
            ))):
                return False
            auth = self._db.scalar(update(Authorization).where(
                Authorization.uid == uid, Authorization.purpose == "initial", Authorization.revoked_at.is_(None),
            ).values(revoked_at=now).returning(Authorization.uid))
            if auth is None:
                return False
            ended = self._db.execute(update(Operation).where(
                Operation.authorization_uid == uid, Operation.purpose == "enrollment", Operation.outcome.is_(None),
            ).values(outcome="revoked",resolved_at=now).returning(Operation.uid,Operation.authentication_key_uid)).all()
            for op_uid,key_uid in ended:
                self._db.execute(update(Challenge).where(
                    Challenge.operation_uid == op_uid, Challenge.consumed_at.is_(None),
                    Challenge.invalidated_at.is_(None),
                ).values(invalidated_at=now))
                self._db.execute(update(Key).where(Key.uid == key_uid, Key.state == "candidate")
                                 .values(state="revoked",revoked_at=now))
            return True

    def candidate(self, operation_uid: UUID, *, lock: bool) -> EnrollmentCandidate | None:
        """Resolve durable candidate upload and public key, not a Session replacement."""
        query = (select(Operation,Key,Authorization.transition_uid).join(Key, Key.uid == Operation.authentication_key_uid)
                 .join(Authorization, Authorization.uid == Operation.authorization_uid).where(
                     Operation.uid == operation_uid,Operation.purpose.in_(("enrollment","transition")),
                 ))
        if lock:
            query = query.with_for_update(of=(Operation,Key)).execution_options(populate_existing=True)
        with operation(self._db):
            result = self._db.execute(query).one_or_none()
            if result is None:
                return None
            o,k,transition_uid = result
            binding = RuntimeBinding(o.runtime_uid,k.uid,o.machine_uid,o.machine_certificate_uid,o.association_uid)
            return EnrollmentCandidate(o.uid,o.authorization_uid,binding,o.authority_epoch,k.public_spki,k.fingerprint,
                                       o.created_at,o.proposal_expires_at,o.recovery_expires_at,RuntimeKeyState(k.state),
                                       RuntimeOperationOutcome(o.outcome) if o.outcome else None,o.original_challenge_uid,transition_uid)

    def add_candidate(self, value: EnrollmentCandidate) -> None:
        """Insert key history before its operation, with both still pending."""
        b = value.binding
        with operation(self._db):
            self._db.execute(insert(Key).values(
                uid=b.authentication_key_uid,runtime_uid=b.runtime_uid,public_spki=value.public_spki,
                fingerprint=value.fingerprint,algorithm="ecdsa-p256-sha256",authority_epoch=value.authority_epoch,
                state="candidate",created_at=value.created_at,
            ))
            self._db.execute(insert(Operation).values(
                uid=value.operation_uid, runtime_uid=b.runtime_uid,authentication_key_uid=b.authentication_key_uid,
                machine_uid=b.machine_uid,machine_certificate_uid=b.machine_certificate_uid,
                association_uid=b.association_uid,purpose="transition" if value.transition_uid else "enrollment",
                authorization_uid=value.authorization_uid,
                authority_epoch=value.authority_epoch,created_at=value.created_at,
                proposal_expires_at=value.proof_expires_at,recovery_expires_at=value.recovery_expires_at,
            ))

    def activate_candidate(self, candidate: EnrollmentCandidate, now: datetime) -> bool:
        """Commit only the exact pending Runtime and candidate; the service owns rollback."""
        b = candidate.binding
        with operation(self._db):
            runtime = self._db.scalar(update(RuntimeRecord).where(
                RuntimeRecord.uid == b.runtime_uid,RuntimeRecord.status == "pending_enrollment",
            ).values(status="active").returning(RuntimeRecord.uid))
            if runtime is None:
                return False
            key = self._db.scalar(update(Key).where(Key.uid == b.authentication_key_uid,Key.state == "candidate")
                                  .values(state="active",proven_at=now,activated_at=now).returning(Key.uid))
            return key is not None

    def transition(self, uid: UUID, *, lock: bool) -> RuntimeKeyTransition | None:
        """Load the exact immutable intent and its current one-way receipt."""
        query = select(Transition).where(Transition.uid == uid)
        if lock:
            query = query.with_for_update().execution_options(populate_existing=True)
        with operation(self._db):
            row = self._db.scalar(query)
        return self.as_transition(row) if row is not None else None

    @staticmethod
    def as_transition(row: Transition) -> RuntimeKeyTransition:
        """Map public transition intent and terminal state for readers and writers."""
        source = TransitionSource(row.source_key_uid, SourceKeyState(row.source_key_state) if row.source_key_state else None,
                                  row.source_association_uid, row.source_association_open)
        return RuntimeKeyTransition(row.uid, row.runtime_uid, source, row.machine_uid, row.machine_certificate_uid,
            row.authority_epoch, TransitionKind(row.kind), row.reason, row.created_at, row.expires_at,
            TransitionState(row.state), row.candidate_key_uid, row.proven_at, row.finished_at, row.result_association_uid)

    def source_matches(self, value: RuntimeKeyTransition, *, lock: bool) -> bool:
        """Verify exact observed source slots, including explicit historical state or absence."""
        r, a, j, m = RuntimeRecord, AgentRecord, AssociationRecord, MachineRecord
        graph = select(r.status).select_from(r).join(a, a.uid == r.agent_uid).join(m, m.uid == value.machine_uid).where(
            r.uid == value.runtime_uid, a.status == "active", m.status == "active",
        )
        active_key = select(Key.uid).where(Key.runtime_uid == value.runtime_uid, Key.state == "active")
        open_interval = select(j.uid).where(j.runtime_uid == value.runtime_uid, j.ended_at.is_(None))
        source = value.source
        with operation(self._db):
            status = self._db.scalar(graph.with_for_update(of=(r,a,m)) if lock else graph)
            if status not in ("active","pending_enrollment"):
                return False
            active = self._db.scalar(active_key.with_for_update() if lock else active_key)
            opened = self._db.scalar(open_interval.with_for_update() if lock else open_interval)
            if active != (source.key_uid if source.key_state is SourceKeyState.ACTIVE else None):
                return False
            if opened != (source.association_uid if source.association_open is True else None):
                return False
            if source.key_uid is not None:
                key_query = select(Key.state, Key.authority_epoch).where(
                    Key.uid == source.key_uid, Key.runtime_uid == value.runtime_uid,
                )
                key = self._db.execute(key_query.with_for_update() if lock else key_query).one_or_none()
                if (key is None or key.state != source.key_state
                        or key.state == "active" and key.authority_epoch != value.authority_epoch):
                    return False
            prior_machine = None
            if source.association_uid is not None:
                association = select(j.machine_uid, j.ended_at).where(
                    j.uid == source.association_uid, j.runtime_uid == value.runtime_uid,
                )
                interval = self._db.execute(association.with_for_update() if lock else association).one_or_none()
                if interval is None or (interval.ended_at is None) is not source.association_open:
                    return False
                prior_machine = interval.machine_uid
        if value.kind is TransitionKind.FORCE_MIGRATE:
            return prior_machine != value.machine_uid
        return (status == "active" and active is not None and opened is not None
                and (prior_machine == value.machine_uid) is (value.kind is TransitionKind.ROTATE))

    def add_transition(self, value: RuntimeKeyTransition) -> None:
        """Record Owner-approved destination intent without claiming an association."""
        with operation(self._db):
            self._db.execute(insert(Transition).values(
                uid=value.uid, runtime_uid=value.runtime_uid, source_key_uid=value.source.key_uid,
                source_key_state=value.source.key_state, source_association_uid=value.source.association_uid,
                source_association_open=value.source.association_open, machine_uid=value.machine_uid,
                machine_certificate_uid=value.machine_certificate_uid, authority_epoch=value.authority_epoch,
                kind=value.kind, state=value.state, reason=value.reason, created_at=value.created_at,
                expires_at=value.expires_at,
            ))

    def open_transition(self, runtime_uid: UUID) -> UUID | None:
        """Find the single unresolved transition without choosing another Runtime."""
        with operation(self._db):
            return self._db.scalar(select(Transition.uid).where(
                Transition.runtime_uid == runtime_uid, Transition.finished_at.is_(None),
            ).with_for_update())

    def set_transition_candidate(self, uid: UUID, key_uid: UUID, now: datetime) -> bool:
        """Attach only the first candidate, during the original preparation window."""
        with operation(self._db):
            return self._db.scalar(update(Transition).where(
                Transition.uid == uid, Transition.state == "prepared", Transition.expires_at > now,
                Transition.candidate_key_uid.is_(None),
            ).values(candidate_key_uid=key_uid).returning(Transition.uid)) is not None

    def prove_transition(self, uid: UUID, key_uid: UUID, now: datetime) -> bool:
        """Witness candidate possession; leave all prior operational authority in place."""
        with operation(self._db):
            found = self._db.scalar(update(Transition).where(
                Transition.uid == uid, Transition.candidate_key_uid == key_uid,
                Transition.state == "prepared", Transition.expires_at > now,
            ).values(state="proven", proven_at=now).returning(Transition.uid))
            if found is None:
                return False
            return self._db.scalar(update(Key).where(Key.uid == key_uid, Key.state == "candidate",
                Key.proven_at.is_(None)).values(proven_at=now).returning(Key.uid)) is not None


    def end_transition(self, uid: UUID, state: TransitionState, now: datetime) -> bool:
        """End an unresolved transition and irreversibly retire its candidate and permits."""
        if state not in (TransitionState.CANCELLED, TransitionState.EXPIRED):
            raise ValueError("Invalid terminal transition reason")
        outcome = "expired" if state is TransitionState.EXPIRED else "revoked"
        with operation(self._db):
            ended = self._db.execute(update(Transition).where(
                Transition.uid == uid, Transition.finished_at.is_(None),
            ).values(state=state, finished_at=now).returning(Transition.candidate_key_uid)).one_or_none()
            if ended is None:
                return False
            auth = select(Authorization.uid).where(Authorization.transition_uid == uid)
            self._db.execute(update(Authorization).where(
                Authorization.transition_uid == uid, Authorization.revoked_at.is_(None),
            ).values(revoked_at=now))
            operations = self._db.scalars(update(Operation).where(
                Operation.authorization_uid.in_(auth), Operation.outcome.is_(None),
            ).values(outcome=outcome, resolved_at=now).returning(Operation.uid)).all()
            if operations:
                self._db.execute(update(Challenge).where(
                    Challenge.operation_uid.in_(operations), Challenge.consumed_at.is_(None),
                    Challenge.invalidated_at.is_(None),
                ).values(invalidated_at=now))
            if ended.candidate_key_uid is not None:
                self._db.execute(update(Key).where(
                    Key.uid == ended.candidate_key_uid, Key.state == "candidate",
                ).values(state="revoked", revoked_at=now))
            return True

    def transfer_authority(self, item: RuntimeKeyTransition, now: datetime) -> None:
        """Invalidate old authority before assigning the new active key or open interval."""
        r = item.runtime_uid
        winner = select(Operation.uid).where(Operation.authentication_key_uid == item.candidate_key_uid)
        with operation(self._db):
            self._db.execute(update(RuntimeRecord).where(RuntimeRecord.uid == r).values(
                fence_counter=RuntimeRecord.fence_counter + 1, status="active",
            ))
            self._db.execute(update(RuntimeSession).where(
                RuntimeSession.runtime_uid == r, RuntimeSession.terminated_at.is_(None),
            ).values(terminated_at=now, termination_reason="key_transition"))
            self._db.execute(update(Operation).where(
                Operation.runtime_uid == r, Operation.outcome.is_(None), ~Operation.uid.in_(winner),
            ).values(outcome="revoked", resolved_at=now))
            self._db.execute(update(Challenge).where(
                Challenge.runtime_uid == r, Challenge.consumed_at.is_(None), Challenge.invalidated_at.is_(None),
            ).values(invalidated_at=now))
            if item.source.key_state is SourceKeyState.ACTIVE:
                self._db.execute(update(Key).where(Key.uid == item.source.key_uid, Key.state == "active")
                                 .values(state="revoked", revoked_at=now))

    def finish_transition(self, item: RuntimeKeyTransition, result: UUID, now: datetime) -> bool:
        """Activate the exact proven candidate and durable receipt, without creating a Session."""
        key_uid = item.candidate_key_uid
        with operation(self._db):
            key = self._db.scalar(update(Key).where(
                Key.uid == key_uid, Key.state == "candidate", Key.proven_at == item.proven_at,
            ).values(state="active", activated_at=now).returning(Key.uid))
            saved = self._db.scalar(update(Transition).where(
                Transition.uid == item.uid, Transition.state == "proven",
                Transition.expires_at > now, Transition.candidate_key_uid == key_uid,
            ).values(state="activated", finished_at=now, result_association_uid=result).returning(Transition.uid))
            op = self._db.scalar(update(Operation).where(
                Operation.authentication_key_uid == key_uid, Operation.purpose == "transition",
                Operation.outcome.is_(None),
            ).values(outcome="committed", resolved_at=now).returning(Operation.uid))
            return key is not None and saved is not None and op is not None
