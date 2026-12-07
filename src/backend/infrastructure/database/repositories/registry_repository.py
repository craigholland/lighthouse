"""Map Registry and audit ports in the caller's explicit transaction scope."""

from dataclasses import asdict
from uuid import UUID

from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.administration import AdministrativeAudit
from src.backend.domain.agent import Agent
from src.backend.domain.errors.registry import RegistryConflictError, RegistryNotFoundError
from src.backend.domain.registry import AgentRuntime, LocalInstallation, Machine, Node, RuntimeLifecycle
from src.backend.domain.runtime_credential import RuntimeCredential
from src.backend.infrastructure.database.models.registry_records import (
    AdministrativeAuditRecord, AgentRecord, AgentRuntimeRecord, MachineRecord, NodeRecord,
    RuntimeCredentialRecord,
)
from src.backend.infrastructure.database.repositories._operations import operation


class RegistryRepository:
    """Return native values; share one worker Session with the audit adapter."""

    def __init__(self, session: Session) -> None:
        """Retain the caller's Session without beginning work."""
        self._session = session

    def get_installation(self) -> LocalInstallation | None:
        """Return the durable Machine/Node pair, or None before initialization."""
        with operation(self._session):
            row = self._session.execute(
                select(MachineRecord.uid, MachineRecord.name, NodeRecord.uid, NodeRecord.machine_uid)
                .join(NodeRecord, NodeRecord.machine_uid == MachineRecord.uid)
            ).one_or_none()
            return LocalInstallation(Machine(*row[:2]), Node(*row[2:])) if row is not None else None

    def list_agents(self) -> tuple[Agent, ...]:
        """Return all retained Agent values."""
        with operation(self._session):
            return tuple(Agent(row.uid, row.name, row.description)
                         for row in self._session.scalars(select(AgentRecord)))

    def list_runtimes(self) -> tuple[AgentRuntime, ...]:
        """Return all retained working-context identities, even when retired."""
        with operation(self._session):
            return tuple(_runtime(row) for row in self._session.scalars(select(AgentRuntimeRecord)))

    def add_installation(self, installation: LocalInstallation) -> None:
        """Stage both local records; outer transaction stages and commits audit."""
        with operation(self._session):
            self._insert(MachineRecord, asdict(installation.machine))
            self._insert(NodeRecord, asdict(installation.node))

    def get_agent(self, agent_uid: UUID) -> Agent | None:
        """Read one Agent detached from the Session."""
        with operation(self._session):
            row = self._session.get(AgentRecord, agent_uid)
            return None if row is None else Agent(row.uid, row.name, row.description)

    def add_agent(self, agent: Agent) -> None:
        """Stage a new logical Agent without imposing name uniqueness."""
        with operation(self._session):
            self._insert(AgentRecord, asdict(agent))

    def get_runtime(self, runtime_uid: UUID, *, for_update: bool = False) -> AgentRuntime | None:
        """Read or lock administrative authority with the caller's transaction."""
        with operation(self._session):
            statement = select(AgentRuntimeRecord).where(AgentRuntimeRecord.uid == runtime_uid)
            if for_update:
                statement = statement.with_for_update().execution_options(populate_existing=True)
            row = self._session.scalar(statement)
            return None if row is None else _runtime(row)

    def add_runtime(self, runtime: AgentRuntime) -> None:
        """Insert a persistent Runtime identity under an existing Agent and Node."""
        with operation(self._session):
            self._insert(AgentRuntimeRecord, {
                "uid": runtime.uid, "agent_uid": runtime.agent_uid, "node_uid": runtime.node_uid,
                "name": runtime.name, "integration_key": runtime.integration_key,
                "lifecycle": runtime.lifecycle.value, "credential_ref": runtime.credential_ref,
                "lifecycle_changed_datetime": runtime.lifecycle_changed_datetime,
            })

    def save_runtime(self, runtime: AgentRuntime) -> None:
        """Update administrative fields only when the immutable identity matches."""
        with operation(self._session):
            current = self.get_runtime(runtime.uid, for_update=True)
            if current is None:
                raise RegistryNotFoundError(error_messages.RUNTIME_DOES_NOT_EXIST)
            if (current.agent_uid, current.node_uid) != (runtime.agent_uid, runtime.node_uid):
                raise RegistryConflictError(error_messages.RUNTIME_ASSOCIATIONS_ARE_IMMUTABLE)
            self._session.execute(update(AgentRuntimeRecord).where(AgentRuntimeRecord.uid == runtime.uid).values(
                name=runtime.name, integration_key=runtime.integration_key,
                lifecycle=runtime.lifecycle.value, credential_ref=runtime.credential_ref,
                lifecycle_changed_datetime=runtime.lifecycle_changed_datetime,
            ))

    def get_credential(self, credential_uid: UUID) -> RuntimeCredential | None:
        """Read only Backend administrative facts, not the Node proof column."""
        c = RuntimeCredentialRecord
        with operation(self._session):
            row = self._session.execute(select(
                c.uid, c.runtime_uid, c.public_key, c.created_datetime, c.saved_datetime, c.revoked_datetime,
            ).where(c.uid == credential_uid)).one_or_none()
            return None if row is None else RuntimeCredential(*row)

    def add_credential(self, credential: RuntimeCredential) -> None:
        """Insert only the public record, leaving proof unset and Node-owned."""
        with operation(self._session):
            self._insert(RuntimeCredentialRecord, asdict(credential))

    def save_credential(self, credential: RuntimeCredential) -> None:
        """Change only save and revocation facts, never public identity or proof."""
        c = RuntimeCredentialRecord
        with operation(self._session):
            current = self.get_credential(credential.uid)
            if current is None:
                raise RegistryNotFoundError(error_messages.CREDENTIAL_DOES_NOT_EXIST)
            if (current.runtime_uid, current.public_key, current.created_datetime) != (
                credential.runtime_uid, credential.public_key, credential.created_datetime,
            ):
                raise RegistryConflictError(error_messages.PUBLIC_CREDENTIAL_FACTS_ARE_IMMUTABLE)
            self._session.execute(update(c).where(c.uid == credential.uid).values(
                saved_datetime=credential.saved_datetime, revoked_datetime=credential.revoked_datetime,
            ))

    def _insert(self, model: type, values: dict) -> None:
        """Translate unique conflicts while preserving other storage failures."""
        try:
            self._session.execute(insert(model).values(**values))
        except IntegrityError as error:
            if getattr(error.orig, "sqlstate", None) == "23505":
                raise RegistryConflictError(error_messages.REGISTRY_IDENTITY_ALREADY_EXISTS) from None
            raise


class AdministrativeAuditRepository:
    """Append safe audit facts without a separate transaction or write path."""

    def __init__(self, session: Session) -> None:
        """Share the explicit worker Session with the registry adapter."""
        self._session = session

    def append(self, record: AdministrativeAudit) -> None:
        """Insert one audit fact or let the caller roll back its complete change."""
        with operation(self._session):
            self._session.execute(insert(AdministrativeAuditRecord).values(**asdict(record)))


def _runtime(row: AgentRuntimeRecord) -> AgentRuntime:
    """Copy an ORM record to an independent native identity."""
    return AgentRuntime(row.uid, row.agent_uid, row.node_uid, row.name, row.integration_key,
                        RuntimeLifecycle(row.lifecycle), row.credential_ref, row.lifecycle_changed_datetime)
