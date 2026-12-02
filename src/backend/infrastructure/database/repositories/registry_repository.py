"""Persist Registry data through the existing worker-local Session."""

from datetime import UTC, datetime
from typing import TypeVar
from uuid import UUID

from sqlalchemy import exists, func, insert, select, text, update
from sqlalchemy.orm import Session
from sqlalchemy.sql import ColumnElement

from src.backend.domain.agent import Agent
from src.backend.domain.agent_runtime import AgentRuntime
from src.backend.domain.machine import Machine
from src.backend.domain.registry_lifecycle import AssociationCloseReason, RegistryStatus, RuntimeStatus
from src.backend.domain.runtime_machine_association import RuntimeMachineAssociation
from src.backend.infrastructure.database.models.registry_records import AgentRecord, AssociationRecord, MachineRecord, RuntimeRecord
from src.backend.infrastructure.database.models.runtime_authority_records import (
    EnrollmentAuthorizationRecord as Authorization,
    MachineCertificateRecord as Certificate,
    RuntimeAuthenticationChallengeRecord as Challenge,
    RuntimeAuthenticationKeyRecord as Key,
    RuntimeAuthenticationOperationRecord as Operation,
    RuntimeCredentialRetirementRecord as Tombstone,
    RuntimeKeyTransitionRecord as Transition,
    RuntimeSessionRecord as RuntimeSession,
)
from src.backend.infrastructure.database.repositories._operations import operation


IdentityRecord = TypeVar("IdentityRecord", AgentRecord, RuntimeRecord, MachineRecord)


class SqlRegistryRepository:
    """Map native values to bounded SQL operations without opening or committing transactions."""

    def __init__(self, session: Session) -> None:
        """Use the Session supplied by the worker-owned transaction graph."""
        self._session = session

    def serialize(self) -> None:
        """Serialize infrequent Owner Registry mutations, after Owner fencing locks."""
        with operation(self._session):
            self._session.execute(text("SELECT pg_catalog.pg_advisory_xact_lock(1279870792, 2)"))

    def _one(self, table: type[IdentityRecord], uid: UUID, lock: bool) -> IdentityRecord | None:
        """Select one exact row; lock only when the caller owns the Registry write fence."""
        statement = select(table).where(table.uid == uid)
        with operation(self._session):
            return self._session.scalars(statement.with_for_update() if lock else statement).one_or_none()

    @staticmethod
    def _agent(r: AgentRecord) -> Agent:
        """Detach logical Agent metadata from its persistence row."""
        return Agent(r.uid, r.name, r.description, RegistryStatus(r.status))

    @staticmethod
    def _runtime(r: RuntimeRecord) -> AgentRuntime:
        """Detach Runtime metadata without changing its parent reference."""
        return AgentRuntime(r.uid, r.agent_uid, r.name, r.description, RuntimeStatus(r.status))

    @staticmethod
    def _machine(r: MachineRecord) -> Machine:
        """Detach lifecycle metadata and normalize stored instants to UTC."""
        return Machine(
            r.uid, r.name, r.registered_at.astimezone(UTC), r.description, r.operating_system,
            RegistryStatus(r.status), r.retired_at.astimezone(UTC) if r.retired_at else None,
        )

    @staticmethod
    def _association(r: AssociationRecord) -> RuntimeMachineAssociation:
        """Detach the full interval with its immutable identities and UTC times."""
        return RuntimeMachineAssociation(
            r.uid, r.runtime_uid, r.machine_uid, r.started_at.astimezone(UTC),
            r.ended_at.astimezone(UTC) if r.ended_at else None,
            AssociationCloseReason(r.close_reason) if r.close_reason else None,
        )

    def agents(self) -> tuple[Agent, ...]:
        """Read stable global Agent inventory."""
        with operation(self._session):
            return tuple(map(self._agent, self._session.scalars(select(AgentRecord).order_by(AgentRecord.uid))))

    def agent(self, uid: UUID, *, lock: bool = False) -> Agent | None:
        """Read one Agent and optionally protect its lifecycle in a write scope."""
        row = self._one(AgentRecord, uid, lock)
        return self._agent(row) if row is not None else None

    def runtimes(self, agent_uid: UUID, *, lock: bool = False) -> tuple[AgentRuntime, ...]:
        """Read one Agent's immutable children, locking in UUID order for cascades."""
        r = RuntimeRecord
        query = select(r).where(r.agent_uid == agent_uid).order_by(r.uid)
        with operation(self._session):
            return tuple(map(self._runtime, self._session.scalars(query.with_for_update() if lock else query)))

    def runtime(self, uid: UUID, *, lock: bool = False) -> AgentRuntime | None:
        """Read one Runtime with optional update lock."""
        row = self._one(RuntimeRecord, uid, lock)
        return self._runtime(row) if row is not None else None

    def machines(self) -> tuple[Machine, ...]:
        """Read stable global Machine inventory."""
        with operation(self._session):
            return tuple(map(self._machine, self._session.scalars(select(MachineRecord).order_by(MachineRecord.uid))))

    def machine(self, uid: UUID, *, lock: bool = False) -> Machine | None:
        """Read one Machine with optional lifecycle lock."""
        row = self._one(MachineRecord, uid, lock)
        return self._machine(row) if row is not None else None

    def _insert_identity(
        self, table: type[AgentRecord | RuntimeRecord | MachineRecord],
        value: Agent | AgentRuntime | Machine, **extra: object,
    ) -> None:
        """Insert common identity metadata plus explicit per-record attributes."""
        with operation(self._session):
            self._session.execute(insert(table).values(
                uid=value.uid, name=value.name, description=value.description, status=value.status.value, **extra,
            ))

    def _set_status(
        self, table: type[AgentRecord | RuntimeRecord], uid: UUID, status: RegistryStatus | RuntimeStatus,
    ) -> None:
        """Change only status for the exact Agent or Runtime locked by the caller."""
        with operation(self._session):
            self._session.execute(update(table).where(table.uid == uid).values(status=status.value))

    def add_agent(self, value: Agent) -> None:
        """Insert an application-generated Agent identity."""
        self._insert_identity(AgentRecord, value)

    def set_agent(self, uid: UUID, status: RegistryStatus) -> None:
        """Persist only the explicitly validated Agent status."""
        self._set_status(AgentRecord, uid, status)

    def add_runtime(self, value: AgentRuntime) -> None:
        """Insert an application-generated Runtime with its permanent parent."""
        self._insert_identity(RuntimeRecord, value, agent_uid=value.agent_uid)

    def set_runtime(self, uid: UUID, status: RuntimeStatus) -> None:
        """Persist only the explicitly validated Runtime status."""
        self._set_status(RuntimeRecord, uid, status)

    def add_machine(self, value: Machine) -> None:
        """Insert an application-generated Machine, never a discovered host."""
        self._insert_identity(MachineRecord, value, operating_system=value.operating_system,
                              registered_at=value.registered_at, retired_at=value.retired_at)

    def set_machine(self, uid: UUID, status: RegistryStatus, retired_at: datetime | None) -> None:
        """Write a validated Machine lifecycle change with its retirement instant."""
        with operation(self._session):
            self._session.execute(update(MachineRecord).where(MachineRecord.uid == uid).values(
                status=status.value, retired_at=retired_at,
            ))

    def history(self, runtime_uid: UUID) -> tuple[RuntimeMachineAssociation, ...]:
        """Read current and closed history in a deterministic timeline."""
        a = AssociationRecord
        with operation(self._session):
            return tuple(map(self._association, self._session.scalars(
                select(a).where(a.runtime_uid == runtime_uid).order_by(a.started_at.desc(), a.uid),
            )))

    def machine_history(self, machine_uid: UUID) -> tuple[tuple[RuntimeMachineAssociation, AgentRuntime], ...]:
        """Read current and historical intervals with their immutable Runtime identities."""
        a, r = AssociationRecord, RuntimeRecord
        with operation(self._session):
            rows = self._session.execute(select(a, r).join(r, r.uid == a.runtime_uid)
                .where(a.machine_uid == machine_uid).order_by(a.started_at.desc(), a.uid))
            return tuple((self._association(interval), self._runtime(runtime)) for interval, runtime in rows)

    def open_for_runtime(self, runtime_uid: UUID) -> RuntimeMachineAssociation | None:
        """Lock the Runtime's globally unique open association, if present."""
        a = AssociationRecord
        with operation(self._session):
            row = self._session.scalars(select(a).where(a.runtime_uid == runtime_uid, a.ended_at.is_(None))
                                         .with_for_update()).one_or_none()
            return self._association(row) if row is not None else None

    def open_for_machine(self, machine_uid: UUID) -> tuple[RuntimeMachineAssociation, ...]:
        """Lock open associations in a stable order for Machine retirement."""
        a = AssociationRecord
        with operation(self._session):
            return tuple(map(self._association, self._session.scalars(
                select(a).where(a.machine_uid == machine_uid, a.ended_at.is_(None)).order_by(a.uid)
                .with_for_update(),
            )))

    def now(self) -> datetime:
        """Measure the actual database clock in the current scope."""
        with operation(self._session):
            return self._session.scalar(select(func.clock_timestamp())).astimezone(UTC)

    def add_association(self, value: RuntimeMachineAssociation) -> None:
        """Immediately insert one open interval; never reuse an existing identity."""
        with operation(self._session):
            self._session.execute(insert(AssociationRecord).values(
                uid=value.uid, runtime_uid=value.runtime_uid, machine_uid=value.machine_uid,
                started_at=value.started_at,
            ))

    def close_association(self, uid: UUID, instant: datetime, reason: AssociationCloseReason) -> None:
        """Immediately close the locked interval before any replacement INSERT."""
        with operation(self._session):
            a = AssociationRecord
            self._session.execute(update(a).where(a.uid == uid).values(ended_at=instant, close_reason=reason.value))

    def has_enrolled_key(self, runtime_uid: UUID) -> bool:
        """Check the occupied active key slot under Registry serialization."""
        with operation(self._session):
            return bool(self._session.scalar(select(exists().where(
                Key.runtime_uid == runtime_uid, Key.state == "active",
            ))))

    def can_reactivate_runtime(self, runtime_uid: UUID, epoch: int) -> bool:
        """Recognize usable retained authority without restoring any terminated Session."""
        join = (select(1).select_from(Key)
                .join(AssociationRecord, AssociationRecord.runtime_uid == Key.runtime_uid)
                .join(MachineRecord, MachineRecord.uid == AssociationRecord.machine_uid)
                .join(Certificate, Certificate.machine_uid == MachineRecord.uid))
        eligible = join.where(
            Key.runtime_uid == runtime_uid, Key.state == "active", Key.authority_epoch == epoch,
            AssociationRecord.ended_at.is_(None), MachineRecord.status == "active",
            Certificate.state == "active", Certificate.authority_epoch == epoch,
            Certificate.not_before <= func.clock_timestamp(), Certificate.not_after > func.clock_timestamp(),
            ~exists().where(Tombstone.kind == "runtime_key", Tombstone.fingerprint == Key.fingerprint),
            ~exists().where(Tombstone.kind == "machine_certificate", Tombstone.fingerprint == Certificate.fingerprint),
        )
        with operation(self._session):
            return bool(self._session.scalar(select(eligible.exists())))

    def _end_pending(
        self,
        instant: datetime,
        authorizations: ColumnElement[bool],
        operations: ColumnElement[bool],
        transitions: ColumnElement[bool],
    ) -> None:
        """Close pending records in scope; never change committed results or unrelated keys."""
        self._session.execute(update(Authorization).where(
            authorizations, Authorization.revoked_at.is_(None), Authorization.consumed_at.is_(None),
        ).values(revoked_at=instant))
        ended_ops = self._session.execute(update(Operation).where(
            operations, Operation.outcome.is_(None),
        ).values(outcome="revoked", resolved_at=instant).returning(
            Operation.uid, Operation.authentication_key_uid,
        )).all()
        ended_transitions = self._session.scalars(update(Transition).where(
            transitions, Transition.finished_at.is_(None),
        ).values(state="cancelled", finished_at=instant).returning(Transition.candidate_key_uid)).all()
        candidate_uids = {row.authentication_key_uid for row in ended_ops}
        candidate_uids.update(uid for uid in ended_transitions if uid is not None)
        if candidate_uids:
            self._session.execute(update(Key).where(
                Key.uid.in_(candidate_uids), Key.state == "candidate",
            ).values(state="revoked", revoked_at=instant))

    def _invalidate_challenges(self, scope: ColumnElement[bool], instant: datetime) -> None:
        """Retire only unused proofs. A consumed proof retains its original evidence."""
        self._session.execute(update(Challenge).where(
            scope, Challenge.consumed_at.is_(None), Challenge.invalidated_at.is_(None),
        ).values(invalidated_at=instant))

    def interrupt_runtime(self, uid: UUID, instant: datetime, *, reason: str, revoke_key: bool) -> None:
        """Atomically terminate the open lease and invalidate pending Runtime authority."""
        with operation(self._session):
            self._session.execute(update(RuntimeRecord).where(RuntimeRecord.uid == uid).values(
                fence_counter=RuntimeRecord.fence_counter + 1,
            ))
            self._session.execute(update(RuntimeSession).where(
                RuntimeSession.runtime_uid == uid, RuntimeSession.terminated_at.is_(None),
            ).values(terminated_at=instant, termination_reason=reason))
            self._end_pending(
                instant, Authorization.runtime_uid == uid, Operation.runtime_uid == uid, Transition.runtime_uid == uid,
            )
            self._invalidate_challenges(Challenge.runtime_uid == uid, instant)
            states = ("candidate", "active") if revoke_key else ("candidate",)
            self._session.execute(update(Key).where(
                Key.runtime_uid == uid, Key.state.in_(states),
            ).values(state="revoked", revoked_at=instant))

    def interrupt_machine_pending(self, uid: UUID, instant: datetime, *, revoke_certificates: bool) -> None:
        """Revoke pending destination authority without terminating an unrelated source lease."""
        with operation(self._session):
            self._end_pending(
                instant, Authorization.machine_uid == uid, Operation.machine_uid == uid, Transition.machine_uid == uid,
            )
            self._invalidate_challenges(Challenge.machine_uid == uid, instant)
            if revoke_certificates:
                self._session.execute(update(Certificate).where(
                    Certificate.machine_uid == uid, Certificate.state.in_(("active", "registered")),
                ).values(state="revoked", revoked_at=instant))

    def revoke_runtime_key(self, uid: UUID, epoch: int) -> bool:
        """End one exact key, its dependent proofs, and any active Runtime authority."""
        with operation(self._session):
            row = self._session.execute(select(Key.runtime_uid, Key.state).where(
                Key.uid == uid, Key.authority_epoch == epoch, Key.state != "revoked",
            ).with_for_update()).one_or_none()
            if row is None:
                return False
            runtime = self.runtime(row.runtime_uid, lock=True)
            instant = self.now()
            if row.state == "active":
                self.interrupt_runtime(row.runtime_uid, instant, reason="key_revoked", revoke_key=True)
                if runtime is not None and runtime.status is RuntimeStatus.ACTIVE:
                    self.set_runtime(row.runtime_uid, RuntimeStatus.PENDING_ENROLLMENT)
                return True
            affected_transition = select(Transition.uid).where(Transition.candidate_key_uid == uid)
            self._end_pending(
                instant, Authorization.transition_uid.in_(affected_transition),
                Operation.authentication_key_uid == uid, Transition.candidate_key_uid == uid,
            )
            self._invalidate_challenges(Challenge.authentication_key_uid == uid, instant)
            self._session.execute(update(Key).where(
                Key.uid == uid, Key.state == "candidate",
            ).values(state="revoked", revoked_at=instant))
            return True

    def revoke_machine_certificate(self, uid: UUID, epoch: int) -> bool:
        """Fence sessions using only this leaf; keep other certificates and keys untouched."""
        with operation(self._session):
            certificate = self._session.scalar(select(Certificate.uid).where(
                Certificate.uid == uid, Certificate.authority_epoch == epoch, Certificate.state != "revoked",
            ).with_for_update())
            if certificate is None:
                return False
            dependents = self._session.scalars(select(RuntimeRecord.uid).join(
                RuntimeSession, RuntimeSession.runtime_uid == RuntimeRecord.uid,
            ).where(RuntimeSession.machine_certificate_uid == uid, RuntimeSession.terminated_at.is_(None))
             .order_by(RuntimeRecord.uid).with_for_update(of=RuntimeRecord)).all()
            instant = self.now()
            self._session.execute(update(Certificate).where(Certificate.uid == uid).values(
                state="revoked", revoked_at=instant,
            ))
            if dependents:
                self._session.execute(update(RuntimeRecord).where(RuntimeRecord.uid.in_(dependents)).values(
                    fence_counter=RuntimeRecord.fence_counter + 1,
                ))
                self._session.execute(update(RuntimeSession).where(
                    RuntimeSession.machine_certificate_uid == uid, RuntimeSession.terminated_at.is_(None),
                ).values(terminated_at=instant, termination_reason="certificate_revoked"))
            self._end_pending(
                instant, Authorization.machine_certificate_uid == uid,
                Operation.machine_certificate_uid == uid, Transition.machine_certificate_uid == uid,
            )
            self._invalidate_challenges(Challenge.machine_certificate_uid == uid, instant)
            return True
