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
from src.backend.domain.runtime_presence import (
    ConnectionState, HEARTBEAT_INTERVAL, MISSED_HEARTBEATS_DIAGNOSTIC, OBSERVATION_FRESHNESS, project_connection,
)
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

    @staticmethod
    def _lease_scope(runtime_uid: UUID, epoch: int, now: datetime):
        """Share lifecycle, fence, exact trust and integration filters between Owner views."""
        l,r,a,m,j,k,c = Lease,Runtime,Agent,Machine,Association,Key,Certificate
        p, i = RuntimeSessionPresenceRecord, RuntimeIntegrationRecord
        authority = and_(l.terminated_at.is_(None),l.authority_epoch==epoch,
            p.integration_uid.is_not_distinct_from(i.uid),
            l.fence_counter==r.fence_counter,r.status=="active",a.status=="active",m.status=="active",
            j.ended_at.is_(None),k.state=="active",c.state=="active",c.not_before<=now,c.not_after>now,
            ~exists().where(Tombstone.kind=="runtime_key",Tombstone.fingerprint==k.fingerprint),
            ~exists().where(Tombstone.kind=="machine_certificate",Tombstone.fingerprint==c.fingerprint))
        base = select(l.uid).select_from(l).join(p,p.session_uid==l.uid).outerjoin(
            i,and_(i.runtime_uid==l.runtime_uid,i.closed_at.is_(None))
            ).join(r,r.uid==l.runtime_uid).join(a,a.uid==r.agent_uid).join(m,m.uid==l.machine_uid
            ).join(j,j.uid==l.association_uid).join(k,k.uid==l.authentication_key_uid).join(c,c.uid==l.machine_certificate_uid
            ).where(l.runtime_uid==runtime_uid)
        return base, authority

    def leases(self, runtime_uid: UUID, epoch: int, now: datetime) -> tuple[LeaseEvidence,...]:
        """Check the exact lease tuple; another valid leaf never substitutes for it."""
        l,p = Lease, RuntimeSessionPresenceRecord
        base, authority = self._lease_scope(runtime_uid, epoch, now)
        current = and_(authority,p.current_lease_expires_at>now,p.execution_verifier.is_not(None))
        query = base.with_only_columns(
            l.uid,l.machine_uid,l.machine_certificate_uid,l.association_uid,l.authentication_key_uid,
            l.authority_epoch,l.fence_counter,l.created_at,l.lease_expires_at,l.terminated_at,l.termination_reason,current,
            p.current_lease_expires_at,p.sequence,p.closed_intent_number,p.integration_uid,
            maintain_column_froms=True,
        ).order_by(l.created_at.desc(),l.uid)
        return tuple(LeaseEvidence(*row) for row in self._rows(query))



    def known_verification_factors(self, runtime_uid: UUID, epoch: int, now: datetime) -> dict[str,str]:
        """Return only specific binding and live transport facts actually observed."""
        integration = RuntimeIntegrationRecord
        with operation(self._db):
            selected = self._db.execute(select(integration.uid,integration.adapter_id,integration.adapter_version,
                integration.protocol_profile_digest,integration.environment_uid,integration.configuration_fingerprint
            ).where(integration.runtime_uid==runtime_uid,integration.closed_at.is_(None))).one_or_none()
        if selected is None:
            return {}
        known = {
            "runtime_uid":str(runtime_uid),"integration_uid":str(selected.uid),"environment_uid":str(selected.environment_uid),
            "adapter_id":selected.adapter_id,"adapter_version":selected.adapter_version,
            "wire_profile_digest":selected.protocol_profile_digest,"configuration_fingerprint":selected.configuration_fingerprint,
        }
        lease = next((row for row in self.leases(runtime_uid,epoch,now)
                      if row.current and row.integration_uid==selected.uid),None)
        if lease is not None:
            known |= {"authentication_key_uid":str(lease.authentication_key_uid),"machine_certificate_uid":str(lease.machine_certificate_uid),
                      "association_uid":str(lease.association_uid),"session_fence":f"{lease.authority_epoch}:{lease.fence_counter}"}
        return known

    def presence(self, runtime_uid: UUID, epoch: int, now: datetime) -> dict:
        """Read five independent dimensions, only using the exact admissible Session and binding."""
        p, i = RuntimeSessionPresenceRecord, RuntimeIntegrationRecord
        base, authority = self._lease_scope(runtime_uid, epoch, now)
        query = base.with_only_columns(
            Lease.uid, Lease.created_at, p.current_lease_expires_at, p.sequence, p.last_accepted_at,
            p.integration_uid, p.observation_snapshot, Certificate.not_after, authority.label("eligible"),
            p.execution_verifier.is_not(None).label("verifier_exists"), maintain_column_froms=True,
        ).where(p.integration_uid.is_not(None)).order_by(authority.desc(), Lease.created_at.desc(), Lease.uid).limit(1)
        with operation(self._db):
            row = self._db.execute(query).one_or_none()
        if row is None:
            return {"connection":"disconnected", "server_time":now, "session_uid":None, "valid_until":None,
                    "connector_health":{"value":"unknown"}, "context_availability":{"value":"unknown"},
                    "operational_state":{"value":"unknown"}}
        expiry = min(row.current_lease_expires_at, row.not_after)
        eligible = row.eligible and (row.verifier_exists or row.current_lease_expires_at <= now)
        state = project_connection(authority_current=eligible, open_session=row.eligible,
                                   lease_expires_at=expiry, now=now)
        observed = row.observation_snapshot or {}
        active = state is ConnectionState.CONNECTED
        proposal_until = proposal_valid_until(observed,row.last_accepted_at,expiry) if active else None
        fresh_proposal = proposal_until is not None and now < proposal_until
        return {
            "connection":state, "server_time":now, "session_uid":row.uid,
            "integration_uid":row.integration_uid, "valid_until":expiry if active else None,
            "lease_expires_at":row.current_lease_expires_at, "last_accepted_at":row.last_accepted_at,
            "sequence":row.sequence,
            "missed_heartbeat_diagnostic":bool(row.eligible and now-(row.last_accepted_at or row.created_at) >= HEARTBEAT_INTERVAL * MISSED_HEARTBEATS_DIAGNOSTIC),
            "adopted_manifest_uid":observed.get("manifest_revision_uid") if active else None,
            "proposal_sample_uid":observed.get("sample_uid") if fresh_proposal else None,
            "proposal_valid_until":proposal_until if fresh_proposal else None,
            "capability_proposals":observed.get("capability_proposals", []) if fresh_proposal else [],
            **{name:_public_dimension(observed.get(name), now, expiry, active) for name in (
                "connector_health","context_availability","operational_state",
            )},
        }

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


def _public_dimension(value: dict | None, now: datetime, lease_end: datetime, active: bool) -> dict:
    """Strip stale observations of their current value without losing sample provenance."""
    if value is None:
        return {"value":"unknown"}
    last_valid = min(datetime.fromisoformat(value["valid_until"]), lease_end)
    fresh = active and now < last_valid
    return {**value, "value":value["value"] if fresh else "unknown", "fresh":fresh, "valid_until":last_valid}

def proposal_valid_until(snapshot: dict, accepted_at: datetime | None, lease_end: datetime) -> datetime | None:
    """Do not let a healthy heartbeat re-age provider proposals from stale context samples."""
    context = snapshot.get("context_availability", {})
    if accepted_at is None or context.get("value")!="available" or "valid_until" not in context:
        return None
    return min(accepted_at+OBSERVATION_FRESHNESS,datetime.fromisoformat(context["valid_until"]),lease_end)
