"""Persist Registry data through the existing worker-local Session."""

from datetime import UTC, datetime
from typing import TypeVar
from uuid import UUID

from sqlalchemy import func, insert, select, text, update
from sqlalchemy.orm import Session

from src.backend.domain.agent import Agent
from src.backend.domain.agent_runtime import AgentRuntime
from src.backend.domain.machine import Machine
from src.backend.domain.registry_lifecycle import AssociationCloseReason, RegistryStatus, RuntimeStatus
from src.backend.domain.runtime_machine_association import RuntimeMachineAssociation
from src.backend.infrastructure.database.models.registry_records import AgentRecord, AssociationRecord, MachineRecord, RuntimeRecord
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
