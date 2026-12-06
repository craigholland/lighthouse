"""Coordinate local registry changes and their atomic administrative audit."""

from datetime import UTC, datetime
from uuid import uuid4

from src.backend.domain.administration import AdministrativeAudit, OwnerAuthority
from src.backend.domain.agent import Agent
from src.backend.domain.errors.registry import RegistryConflictError, RegistryNotFoundError
from src.backend.domain.registry import AgentRuntime, LocalInstallation, Machine, Node
from src.backend.services.contracts.administrative_audit import AdministrativeAuditRepository
from src.backend.services.contracts.registry_repository import RegistryRepository
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.models.registry import (
    AgentRegistration, LocalInstallationCreate, RegistryView, RuntimeRegistration,
)


class RegistryService:
    """Own registration; adapters enforce native Owner authority before calling.

    PostgreSQL/audit implementations share the supplied worker-local Session.
    This Service never authenticates Runtimes, issues keys or assigns roles.
    """

    def __init__(
        self, repository: RegistryRepository, transactions: TransactionManager,
        audit: AdministrativeAuditRepository,
    ) -> None:
        """Retain explicitly injected storage and audit without opening resources."""
        self._repository = repository
        self._transactions = transactions
        self._audit = audit

    def _view(self) -> RegistryView:
        """Translate identities within the caller's already established scope."""
        return RegistryView(
            installation=self._repository.get_installation(),
            agents=self._repository.list_agents(),
            runtimes=self._repository.list_runtimes(),
        )

    def snapshot(self) -> RegistryView:
        """Read identities, propagating PersistenceError instead of empty data."""
        with self._transactions.transaction(read_only=True):
            return self._view()

    def initialize_local_installation(
        self, request: LocalInstallationCreate, *, owner: OwnerAuthority,
    ) -> RegistryView:
        """Create stable Machine/Node once with atomic audit, or report a conflict.

        No discovery, process launch or startup DDL occurs. PersistenceError
        propagates, including unknown commit; inspect snapshot before retrying.
        """
        machine = Machine(uuid4(), request.machine_name)
        installation = LocalInstallation(machine, Node(uuid4(), machine.uid))
        with self._transactions.transaction():
            if self._repository.get_installation() is not None:
                raise RegistryConflictError("local installation already exists")
            self._repository.add_installation(installation)
            self._audit.append(AdministrativeAudit(
                uuid4(), "installation.register", owner.actor, installation.node.uid, datetime.now(UTC),
            ))
            result = self._view()
        return result

    def register_agent(self, request: AgentRegistration, *, owner: OwnerAuthority) -> RegistryView:
        """Register a logical identity without Agent lifecycle or provider I/O."""
        agent = Agent(uuid4(), request.name, request.description)
        with self._transactions.transaction():
            self._repository.add_agent(agent)
            self._audit.append(AdministrativeAudit(
                uuid4(), "agent.register", owner.actor, agent.uid, datetime.now(UTC),
            ))
            result = self._view()
        return result

    def register_runtime(self, request: RuntimeRegistration, *, owner: OwnerAuthority) -> RegistryView:
        """Create one ENABLED context without claiming credentials or participation.

        Raises:
            RegistryNotFoundError: The logical Agent does not exist.
            RegistryConflictError: Local initialization has not completed.
            PersistenceError: Registration/audit commit cannot be confirmed.
        """
        with self._transactions.transaction():
            installation = self._repository.get_installation()
            if installation is None:
                raise RegistryConflictError("initialize the local installation first")
            if self._repository.get_agent(request.agent_uid) is None:
                raise RegistryNotFoundError("Agent does not exist")
            runtime = AgentRuntime(uuid4(), request.agent_uid, installation.node.uid, request.name, request.integration_key)
            self._repository.add_runtime(runtime)
            self._audit.append(AdministrativeAudit(
                uuid4(), "runtime.register", owner.actor, runtime.uid, datetime.now(UTC),
            ))
            result = self._view()
        return result
