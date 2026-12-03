"""Persist Session proposals, one-use proofs and leases in the caller's PostgreSQL scope."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import and_, exists, func, insert, select, text, update
from sqlalchemy.orm import Session

from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.runtime_operation import (
    ActiveRuntimeAuthority, RuntimeChallenge, RuntimeOperationOutcome, RuntimeProofPurpose, SessionOperation,
)
from src.backend.domain.runtime_session import RuntimeBinding, RuntimeFence, RuntimeSession, SessionMode, SessionProposal
from src.backend.domain.runtime_presence import RuntimeSessionPresence
from src.backend.services.contracts.runtime_integration import RuntimeIntegrationStore
from src.backend.services.contracts.runtime_presence_store import RuntimePresenceStore
from src.backend.infrastructure.database.models.registry_records import AgentRecord, AssociationRecord, MachineRecord, RuntimeRecord
from src.backend.infrastructure.database.models.runtime_authority_records import (
    MachineCertificateRecord, RuntimeAuthenticationChallengeRecord, RuntimeAuthenticationKeyRecord,
    RuntimeAuthenticationOperationRecord, RuntimeCredentialRetirementRecord, RuntimeSessionRecord,
)
from src.backend.infrastructure.database.models.runtime_presence_records import (
    RuntimePresenceChallengeRecord, RuntimeSessionPresenceRecord,
)
from src.backend.infrastructure.database.repositories._operations import operation

_Challenge = RuntimeAuthenticationChallengeRecord
_Operation = RuntimeAuthenticationOperationRecord
_Session = RuntimeSessionRecord


def _binding(row: _Operation | _Challenge | _Session) -> RuntimeBinding:
    """Convert an exact stored relationship to a native binding."""
    return RuntimeBinding(row.runtime_uid, row.authentication_key_uid, row.machine_uid,
                          row.machine_certificate_uid, row.association_uid)


def _bound_values(binding: RuntimeBinding, epoch: int) -> dict[str, UUID | int]:
    """Flatten public authority identities for typed columns."""
    return dict(runtime_uid=binding.runtime_uid, authentication_key_uid=binding.authentication_key_uid,
                machine_uid=binding.machine_uid, machine_certificate_uid=binding.machine_certificate_uid,
                association_uid=binding.association_uid, authority_epoch=epoch)


class SqlRuntimeSessionStore:
    """Use the same worker-local Session as Registry, installation and audit."""

    def __init__(self, session: Session, presence: RuntimePresenceStore, integrations: RuntimeIntegrationStore) -> None:
        """Keep the explicit worker Session and its same-transaction projection store."""
        self._db = session
        self._presence = presence
        self._integrations = integrations

    def authority(self, binding: RuntimeBinding, *, lock: bool) -> ActiveRuntimeAuthority | None:
        """Return a single exact active graph, excluding retired public fingerprints."""
        a, r, m, j = AgentRecord, RuntimeRecord, MachineRecord, AssociationRecord
        k, c, retired = RuntimeAuthenticationKeyRecord, MachineCertificateRecord, RuntimeCredentialRetirementRecord
        query = (
            select(r.fence_counter, k.authority_epoch, k.public_spki, c.fingerprint, c.not_before, c.not_after)
            .select_from(r).join(a, a.uid == r.agent_uid)
            .join(j, j.runtime_uid == r.uid).join(m, m.uid == j.machine_uid)
            .join(k, k.runtime_uid == r.uid).join(c, c.machine_uid == m.uid)
            .where(
                r.uid == binding.runtime_uid, j.uid == binding.association_uid, m.uid == binding.machine_uid,
                k.uid == binding.authentication_key_uid, c.uid == binding.machine_certificate_uid,
                a.status == "active", r.status == "active", m.status == "active", j.ended_at.is_(None),
                k.state == "active", c.state == "active", k.authority_epoch == c.authority_epoch,
                ~exists().where(retired.kind == "runtime_key", retired.fingerprint == k.fingerprint),
                ~exists().where(retired.kind == "machine_certificate", retired.fingerprint == c.fingerprint),
            )
        )
        if lock:
            query = query.with_for_update(of=(r, a, j, m, k, c))
        with operation(self._db):
            row = self._db.execute(query).one_or_none()
        if row is None:
            return None
        integration = self._integrations.current(binding.runtime_uid, lock=lock)
        return ActiveRuntimeAuthority(binding, RuntimeFence(row.authority_epoch, row.fence_counter),
                                      row.fingerprint, row.public_spki, row.not_before, row.not_after,
                                      None if integration is None else integration.uid)

    def now(self) -> datetime:
        """Sample actual time rather than a transaction-start statement constant."""
        with operation(self._db):
            return self._db.scalar(select(func.clock_timestamp())).astimezone(UTC)

    def operation(self, uid: UUID, *, lock: bool) -> SessionOperation | None:
        """Read the exact proposal and receipt only for Session operations."""
        query = select(_Operation).where(_Operation.uid == uid, _Operation.purpose.in_(("session_create", "session_replace")))
        with operation(self._db):
            row = self._db.scalars(query.with_for_update().execution_options(populate_existing=True) if lock else query).one_or_none()
            if row is None:
                return None
            proposal = SessionProposal(
                row.expected_session_uid, row.expected_session_lease_expires_at,
                RuntimeFence(row.authority_epoch, row.expected_counter), row.proposed_session_uid,
                RuntimeFence(row.authority_epoch, row.proposed_counter),
            )
            return SessionOperation(
                row.uid, _binding(row), SessionMode.CREATE if row.purpose == "session_create" else SessionMode.REPLACE,
                row.execution_verifier, row.created_at, row.proposal_expires_at, row.recovery_expires_at, proposal,
                row.original_challenge_uid, row.verified_at, row.approved_owner_session_uid,
                row.approved_owner_grant_uid, row.approval_expires_at,
                RuntimeOperationOutcome(row.outcome) if row.outcome else None, row.resolved_at, row.result_session_uid, row.integration_uid,
            )

    def add_operation(self, value: SessionOperation) -> None:
        """Append an immutable unproven proposal; no Session or counter is modified."""
        p = value.proposal
        with operation(self._db):
            self._db.execute(insert(_Operation).values(
                uid=value.uid, **_bound_values(value.binding, p.expected_fence.authority_epoch),
                purpose="session_create" if value.mode is SessionMode.CREATE else "session_replace",
                execution_verifier=value.execution_verifier, created_at=value.created_at,
                integration_uid=value.integration_uid,
                proposal_expires_at=value.proposal_expires_at, recovery_expires_at=value.recovery_expires_at,
                expected_session_uid=p.expected_session_uid,
                expected_session_lease_expires_at=p.expected_session_lease_expires_at,
                expected_counter=p.expected_fence.counter, proposed_session_uid=p.proposed_session_uid,
                proposed_counter=p.proposed_fence.counter,
            ))

    def challenge(self, uid: UUID, *, lock: bool) -> RuntimeChallenge | None:
        """Return stored proof bounds without exposing any raw server nonce."""
        query = select(_Challenge).where(_Challenge.uid == uid)
        with operation(self._db):
            row = self._db.scalars(query.with_for_update().execution_options(populate_existing=True) if lock else query).one_or_none()
            if row is None:
                return None
            return RuntimeChallenge(
                row.uid, row.operation_uid, _binding(row), row.authority_epoch, RuntimeProofPurpose(row.purpose),
                row.nonce_verifier, row.issued_at, row.expires_at, row.consumed_at, row.invalidated_at,
            )

    def add_challenge(self, value: RuntimeChallenge) -> None:
        """Append a bounded nonce verifier bound to the current operation and tuple."""
        with operation(self._db):
            self._db.execute(insert(_Challenge).values(
                uid=value.uid, operation_uid=value.operation_uid,
                **_bound_values(value.binding, value.authority_epoch), purpose=value.purpose.value,
                nonce_verifier=value.nonce_verifier, issued_at=value.issued_at, expires_at=value.expires_at,
            ))

    def challenge_counts(self, binding: RuntimeBinding, now: datetime) -> tuple[int, int, int, int]:
        """Read aggregate admission counts while the caller holds Registry serialization."""
        recent = _Challenge.issued_at > now - timedelta(minutes=1)
        cert = _Challenge.machine_certificate_uid == binding.machine_certificate_uid
        open_now = and_(_Challenge.consumed_at.is_(None), _Challenge.invalidated_at.is_(None), _Challenge.expires_at > now)
        target = _Challenge.runtime_uid == binding.runtime_uid
        with operation(self._db):
            row = self._db.execute(select(
                func.count().filter(recent & cert), func.count().filter(recent),
                func.count().filter(open_now & cert & target), func.count().filter(open_now),
            ).select_from(_Challenge).where(recent | open_now)).one()
            presence_proof, presence = RuntimePresenceChallengeRecord, RuntimeSessionPresenceRecord
            presence_pair = self._db.scalar(select(func.count()).select_from(presence_proof).join(
                presence, presence.uid == presence_proof.presence_uid,
            ).join(_Session, _Session.uid == presence.session_uid).where(
                presence_proof.expires_at > now, presence.runtime_uid == binding.runtime_uid,
                _Session.machine_certificate_uid == binding.machine_certificate_uid,
            ))
        return row[0], row[1], row[2] + presence_pair, row[3]

    def consume(self, challenge_uid: UUID, now: datetime) -> bool:
        """Conditionally consume a current nonce; consumed and invalidated rows stay terminal."""
        with operation(self._db):
            query = update(_Challenge).where(
                _Challenge.uid == challenge_uid, _Challenge.issued_at <= now, _Challenge.expires_at > now,
                _Challenge.consumed_at.is_(None), _Challenge.invalidated_at.is_(None),
            ).values(consumed_at=now).returning(_Challenge.uid)
            return self._db.scalar(query) is not None

    def redact_expired_verifiers(self) -> None:
        """Run the migration's bounded one-way redaction under the current transaction."""
        with operation(self._db):
            self._db.execute(text("SET LOCAL statement_timeout = '750ms'"))
            self._db.execute(text("SET LOCAL lock_timeout = '250ms'"))
            self._db.execute(text("SELECT public.lighthouse_expire_runtime_verifiers()"))

    def invalidate_pending(self, operation_uid: UUID, now: datetime) -> None:
        """End every currently outstanding proof belonging to the exact operation."""
        with operation(self._db):
            self._db.execute(update(_Challenge).where(
                _Challenge.operation_uid == operation_uid, _Challenge.consumed_at.is_(None),
                _Challenge.invalidated_at.is_(None),
            ).values(invalidated_at=now))

    def _session_value(self, query, *, lock: bool) -> RuntimeSession | None:
        """Read a lease with its original operation's hash-only secret evidence."""
        query = query.join(_Operation, _Operation.uid == _Session.operation_uid)
        if lock:
            query = query.with_for_update(of=_Session)
        with operation(self._db):
            result = self._db.execute(query).one_or_none()
            if result is None:
                return None
            row, verifier, integration_uid = result
            fence = RuntimeFence(row.authority_epoch, row.fence_counter)
            current = self._presence.current(row.uid, lock=lock, include_verifier=True)
            if (current is None or current.fence != fence or current.runtime_uid != row.runtime_uid
                    or current.integration_uid != integration_uid):
                raise PersistenceError()
            return RuntimeSession(row.uid, row.operation_uid, _binding(row), fence, verifier,
                                  row.created_at, row.lease_expires_at, row.terminated_at, integration_uid,
                                  current.current_lease_expires_at, current.execution_verifier,
                                  current.sequence, current.closed_intent_number)

    def active_slot(self, runtime_uid: UUID) -> RuntimeSession | None:
        """Lock exactly the unclosed slot, leaving lease interpretation to fresh policy."""
        return self._session_value(select(_Session, _Operation.execution_verifier, _Operation.integration_uid).where(
            _Session.runtime_uid == runtime_uid, _Session.terminated_at.is_(None),
        ), lock=True)

    def result_session(self, session_uid: UUID, *, lock: bool) -> RuntimeSession | None:
        """Read one exact Session including historical closure, never a different active slot."""
        return self._session_value(select(_Session, _Operation.execution_verifier, _Operation.integration_uid).where(
            _Session.uid == session_uid,
        ), lock=lock)

    def invalidate_integration(self, runtime_uid: UUID, now: datetime) -> None:
        """Fence exact Session authority without changing enrollment or key history."""
        operations = select(_Operation.uid).where(
            _Operation.runtime_uid == runtime_uid, _Operation.purpose.in_(("session_create", "session_replace")),
        )
        with operation(self._db):
            self._db.execute(update(RuntimeRecord).where(RuntimeRecord.uid == runtime_uid).values(
                fence_counter=RuntimeRecord.fence_counter + 1,
            ))
            self._db.execute(update(_Session).where(
                _Session.runtime_uid == runtime_uid, _Session.terminated_at.is_(None),
            ).values(terminated_at=now, termination_reason="integration_rebound"))
            self._db.execute(update(_Operation).where(
                _Operation.uid.in_(operations), _Operation.outcome.is_(None),
            ).values(outcome="revoked", resolved_at=now))
            self._db.execute(update(_Challenge).where(
                _Challenge.operation_uid.in_(operations), _Challenge.consumed_at.is_(None),
                _Challenge.invalidated_at.is_(None),
            ).values(invalidated_at=now))

    def advance(self, runtime_uid: UUID, expected: int, proposed: int) -> bool:
        """Commit only the requested next counter; zero rows is not authorization."""
        with operation(self._db):
            result = self._db.scalar(update(RuntimeRecord).where(
                RuntimeRecord.uid == runtime_uid, RuntimeRecord.fence_counter == expected,
                RuntimeRecord.fence_counter + 1 == proposed,
            ).values(fence_counter=proposed).returning(RuntimeRecord.uid))
        return result is not None

    def add_session(self, value: RuntimeSession) -> None:
        """Append the exact UUID and binding protected by operation and slot constraints."""
        with operation(self._db):
            self._db.execute(insert(_Session).values(
                uid=value.uid, **_bound_values(value.binding, value.fence.authority_epoch),
                operation_uid=value.operation_uid, fence_counter=value.fence.counter,
                created_at=value.created_at, lease_expires_at=value.lease_expires_at,
            ))
            self._presence.add(RuntimeSessionPresence(
                uuid4(), value.uid, value.binding.runtime_uid, value.integration_uid, value.fence,
                value.lease_expires_at, value.execution_verifier,
            ))

    def terminate(self, session_uid: UUID, now: datetime, reason: str) -> bool:
        """Close an open lease without changing its original expiration or authority."""
        with operation(self._db):
            return self._db.scalar(update(_Session).where(
                _Session.uid == session_uid, _Session.terminated_at.is_(None),
            ).values(terminated_at=now, termination_reason=reason).returning(_Session.uid)) is not None

    def finish(self, operation_uid: UUID, outcome: RuntimeOperationOutcome,
               now: datetime, result_uid: UUID | None) -> bool:
        """Persist a terminal receipt only while the operation is unfinished."""
        return self._update_operation(operation_uid, (), outcome=outcome.value, resolved_at=now,
                                      result_session_uid=result_uid)

    def mark_initial_challenge(self, operation_uid: UUID, challenge_uid: UUID) -> bool:
        """Keep the first issued challenge permanently tied to the original intent."""
        return self._update_operation(operation_uid, (_Operation.original_challenge_uid.is_(None),),
                                      original_challenge_uid=challenge_uid)

    def verify_replacement(self, operation_uid: UUID, now: datetime) -> bool:
        """Record exact possession evidence before the Owner can approve replacement."""
        return self._update_operation(operation_uid, (_Operation.purpose == "session_replace",
                                                      _Operation.verified_at.is_(None)), verified_at=now)

    def approve_replacement(self, operation_uid: UUID, session_uid: UUID, grant_uid: UUID,
                            deadline: datetime) -> bool:
        """Record immutable Owner approval for a verified exact replacement proposal."""
        return self._update_operation(
            operation_uid, (_Operation.purpose == "session_replace", _Operation.verified_at.is_not(None),
                            _Operation.approved_owner_grant_uid.is_(None)),
            approved_owner_session_uid=session_uid, approved_owner_grant_uid=grant_uid, approval_expires_at=deadline,
        )

    def _update_operation(self, uid: UUID, filters: tuple, **values) -> bool:
        """Apply a bounded one-way capability without reopening terminal history."""
        with operation(self._db):
            query = update(_Operation).where(_Operation.uid == uid, _Operation.outcome.is_(None), *filters)
            return self._db.scalar(query.values(**values).returning(_Operation.uid)) is not None
