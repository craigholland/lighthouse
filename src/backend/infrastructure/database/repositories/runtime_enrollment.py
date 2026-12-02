"""Map initial Runtime enrollment and public Machine certificates to PostgreSQL."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import exists, insert, select, update
from sqlalchemy.orm import Session

from src.backend.domain.machine_certificate import MachineCertificate, MachineCertificateState, MachineLeaf
from src.backend.domain.runtime_enrollment import (
    EnrollmentAuthorization, EnrollmentCandidate, EnrollmentTarget, RuntimeKeyState,
)
from src.backend.domain.runtime_operation import RuntimeOperationOutcome
from src.backend.domain.runtime_session import RuntimeBinding
from src.backend.infrastructure.database.models.registry_records import AgentRecord, AssociationRecord, MachineRecord, RuntimeRecord
from src.backend.infrastructure.database.models.runtime_authority_records import (
    EnrollmentAuthorizationRecord as Authorization, MachineCertificateRecord as Certificate,
    RuntimeAuthenticationChallengeRecord as Challenge, RuntimeAuthenticationKeyRecord as Key,
    RuntimeAuthenticationOperationRecord as Operation, RuntimeCredentialRetirementRecord as Retirement,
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
        """Read one precisely bound initial grant with only its hash verifier."""
        query = select(Authorization).where(Authorization.uid == uid,Authorization.purpose == "initial")
        with operation(self._db):
            r = self._db.scalars(query.with_for_update().execution_options(populate_existing=True)
                                 if lock else query).one_or_none()
            if r is None:
                return None
            target = EnrollmentTarget(r.runtime_uid,r.machine_uid,r.machine_certificate_uid,r.association_uid)
            return EnrollmentAuthorization(r.uid,target,r.owner_operation_uid,r.authority_epoch,r.verifier,
                                           r.issued_at,r.expires_at,r.consumed_at,r.revoked_at)

    def add_authorization(self, value: EnrollmentAuthorization) -> None:
        """Append the initial authorization; its plaintext never reaches SQL."""
        t = value.target
        with operation(self._db):
            self._db.execute(insert(Authorization).values(
                uid=value.uid,runtime_uid=t.runtime_uid,machine_uid=t.machine_uid,
                machine_certificate_uid=t.machine_certificate_uid,association_uid=t.association_uid,
                owner_operation_uid=value.owner_operation_uid,authority_epoch=value.authority_epoch,
                verifier=value.verifier,issued_at=value.issued_at,expires_at=value.expires_at,purpose="initial",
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
                Authorization.uid == uid,Authorization.purpose == "initial",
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
        """Resolve durable initial upload outcome and public key, not a replacement."""
        query = select(Operation,Key).join(Key, Key.uid == Operation.authentication_key_uid).where(
            Operation.uid == operation_uid,Operation.purpose == "enrollment",
        )
        if lock:
            query = query.with_for_update(of=(Operation,Key)).execution_options(populate_existing=True)
        with operation(self._db):
            result = self._db.execute(query).one_or_none()
            if result is None:
                return None
            o,k = result
            binding = RuntimeBinding(o.runtime_uid,k.uid,o.machine_uid,o.machine_certificate_uid,o.association_uid)
            return EnrollmentCandidate(o.uid,o.authorization_uid,binding,o.authority_epoch,k.public_spki,k.fingerprint,
                                       o.created_at,o.proposal_expires_at,o.recovery_expires_at,RuntimeKeyState(k.state),
                                       RuntimeOperationOutcome(o.outcome) if o.outcome else None,o.original_challenge_uid)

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
                association_uid=b.association_uid,purpose="enrollment",authorization_uid=value.authorization_uid,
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
