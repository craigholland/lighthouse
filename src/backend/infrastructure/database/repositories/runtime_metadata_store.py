"""Project only non-secret columns for ordinary authenticated Owner observation."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import and_, exists, select
from sqlalchemy.orm import Session

from src.backend.domain.machine_certificate import MachineCertificate, MachineCertificateState, MachineLeaf
from src.backend.domain.runtime_authentication_metadata import (
    AuditEvidence, AuthenticationOperationEvidence, AuthorizationEvidence, KeyEvidence, LeaseEvidence,
)
from src.backend.domain.runtime_key_transition import RuntimeKeyTransition
from src.backend.domain.runtime_session import RuntimeFence, SessionProposal
from src.backend.infrastructure.database.models.owner_audit_record import OwnerAuditRecord as Audit
from src.backend.infrastructure.database.models.registry_records import (
    AgentRecord as Agent, AssociationRecord as Association, MachineRecord as Machine, RuntimeRecord as Runtime,
)
from src.backend.infrastructure.database.models.runtime_authority_records import (
    EnrollmentAuthorizationRecord as Authorization, MachineCertificateRecord as Certificate,
    RuntimeAuthenticationKeyRecord as Key, RuntimeAuthenticationOperationRecord as Operation,
    RuntimeCredentialRetirementRecord as Tombstone, RuntimeKeyTransitionRecord as Transition, RuntimeSessionRecord as Lease,
)
from src.backend.infrastructure.database.models.runtime_presence_records import RuntimeIntegrationRecord, RuntimeSessionPresenceRecord
from src.backend.infrastructure.database.repositories._operations import operation
from src.backend.infrastructure.database.repositories.runtime_enrollment import SqlRuntimeEnrollmentStore

_HISTORY_LIMIT = 128


class SqlRuntimeMetadataStore:
    """Bound every recent history section and leave authority decisions to its owner."""

    def __init__(self, session: Session) -> None:
        """Use the caller's existing worker-local read scope."""
        self._db = session

    def _rows(self, query) -> list:
        """Take the newest bounded rows after caller-supplied stable ordering."""
        with operation(self._db):
            return self._db.execute(query.limit(_HISTORY_LIMIT)).all()

    def certificates(self, machine_uid: UUID) -> tuple[MachineCertificate,...]:
        """Select public certificate identity and observations without secret fields."""
        rows = self._rows(select(Certificate).where(Certificate.machine_uid==machine_uid)
                          .order_by(Certificate.registered_at.desc(),Certificate.uid))
        return tuple(self.certificate(row[0]) for row in rows)

    @staticmethod
    def certificate(r: Certificate) -> MachineCertificate:
        """Map one certificate to the same native state used by admission."""
        leaf = MachineLeaf(r.fingerprint,r.issuer_fingerprint,r.public_key_fingerprint,r.serial,r.not_before,r.not_after)
        return MachineCertificate(r.uid,r.machine_uid,leaf,r.authority_epoch,MachineCertificateState(r.state),
            r.registered_at,r.observed_at,r.activated_at,r.revoked_at,r.network_revocation_observed_at)

    def authorizations(self, runtime_uid: UUID) -> tuple[AuthorizationEvidence,...]:
        """Select authorization receipt metadata without ever projecting the verifier."""
        a = Authorization
        rows = self._rows(select(a.uid,a.machine_uid,a.machine_certificate_uid,a.association_uid,a.transition_uid,
            a.purpose,a.authority_epoch,a.issued_at,a.expires_at,a.consumed_at,a.revoked_at)
            .where(a.runtime_uid==runtime_uid).order_by(a.issued_at.desc(),a.uid))
        return tuple(AuthorizationEvidence(*row) for row in rows)

    def keys(self, runtime_uid: UUID) -> tuple[KeyEvidence,...]:
        """Prefer the current key in the bounded history, and select only public metadata."""
        k = Key
        rows = self._rows(select(k.uid,k.fingerprint,k.algorithm,k.authority_epoch,k.state,k.created_at,
            k.proven_at,k.activated_at,k.revoked_at).where(k.runtime_uid==runtime_uid)
            .order_by((k.state=="active").desc(),k.created_at.desc(),k.uid))
        return tuple(KeyEvidence(*row) for row in rows)

    def leases(self, runtime_uid: UUID, epoch: int, now: datetime) -> tuple[LeaseEvidence,...]:
        """Check the exact lease tuple; another valid leaf never substitutes for it."""
        l,r,a,m,j,k,c = Lease,Runtime,Agent,Machine,Association,Key,Certificate
        p, i = RuntimeSessionPresenceRecord, RuntimeIntegrationRecord
        current = and_(l.terminated_at.is_(None),p.current_lease_expires_at>now,l.authority_epoch==epoch,
            p.integration_uid.is_not_distinct_from(i.uid), p.execution_verifier.is_not(None),
            l.fence_counter==r.fence_counter,r.status=="active",a.status=="active",m.status=="active",
            j.ended_at.is_(None),k.state=="active",c.state=="active",c.not_before<=now,c.not_after>now,
            ~exists().where(Tombstone.kind=="runtime_key",Tombstone.fingerprint==k.fingerprint),
            ~exists().where(Tombstone.kind=="machine_certificate",Tombstone.fingerprint==c.fingerprint))
        query = select(l.uid,l.machine_uid,l.machine_certificate_uid,l.association_uid,l.authentication_key_uid,
            l.authority_epoch,l.fence_counter,l.created_at,l.lease_expires_at,l.terminated_at,l.termination_reason,current,
            p.current_lease_expires_at,p.sequence,p.closed_intent_number,p.integration_uid,
            ).select_from(l).join(p,p.session_uid==l.uid).outerjoin(i,and_(i.runtime_uid==l.runtime_uid,i.closed_at.is_(None))
            ).join(r,r.uid==l.runtime_uid).join(a,a.uid==r.agent_uid).join(m,m.uid==l.machine_uid
            ).join(j,j.uid==l.association_uid).join(k,k.uid==l.authentication_key_uid).join(c,c.uid==l.machine_certificate_uid
            ).where(l.runtime_uid==runtime_uid).order_by(l.created_at.desc(),l.uid)
        return tuple(LeaseEvidence(*row) for row in self._rows(query))

    @staticmethod
    def _operation_query():
        """Build the fixed operation projection without proof or execution material."""
        o = Operation
        return select(o.uid,o.runtime_uid,o.authentication_key_uid,o.machine_uid,o.machine_certificate_uid,
            o.association_uid,o.authorization_uid,o.authority_epoch,o.purpose,o.created_at,o.proposal_expires_at,
            o.verified_at,o.approval_expires_at,o.outcome,o.resolved_at,o.result_session_uid,
            o.expected_session_uid,o.expected_session_lease_expires_at,o.expected_counter,
            o.proposed_session_uid,o.proposed_counter)

    @staticmethod
    def _operation_value(row) -> AuthenticationOperationEvidence:
        """Return one exact proposal only for operations that originally proposed a Session."""
        proposal = None
        if row.proposed_session_uid is not None:
            proposal = SessionProposal(row.expected_session_uid,row.expected_session_lease_expires_at,
                RuntimeFence(row.authority_epoch,row.expected_counter),row.proposed_session_uid,
                RuntimeFence(row.authority_epoch,row.proposed_counter))
        return AuthenticationOperationEvidence(*row[:16],proposal)

    def operations(self, runtime_uid: UUID) -> tuple[AuthenticationOperationEvidence,...]:
        """Show a bounded recent history including proposal identifiers for explicit approval."""
        o = Operation
        rows = self._rows(self._operation_query().where(o.runtime_uid==runtime_uid)
                          .order_by((o.outcome.is_(None)).desc(),o.created_at.desc(),o.uid))
        return tuple(self._operation_value(row) for row in rows)

    def operation(self, uid: UUID) -> AuthenticationOperationEvidence | None:
        """Resolve public evidence only for the original operation UID."""
        rows = self._rows(self._operation_query().where(Operation.uid==uid))
        return self._operation_value(rows[0]) if rows else None

    def transitions(self, runtime_uid: UUID) -> tuple[RuntimeKeyTransition,...]:
        """Prefer the exact unresolved transition within the bounded recent history."""
        t = Transition
        rows = self._rows(select(t).where(t.runtime_uid==runtime_uid)
            .order_by((t.finished_at.is_(None)).desc(),t.created_at.desc(),t.uid))
        return tuple(SqlRuntimeEnrollmentStore.as_transition(row[0]) for row in rows)

    def audits(self, runtime_uid: UUID) -> tuple[AuditEvidence,...]:
        """Select only immutable sanitized event kind, outcome, reason and timestamp."""
        a = Audit
        rows = self._rows(select(a.uid,a.kind,a.outcome,a.reason,a.occurred_at)
            .where(a.runtime_uid==runtime_uid).order_by(a.occurred_at.desc(),a.uid))
        return tuple(AuditEvidence(*row) for row in rows)
