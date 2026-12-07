"""Coordinate local registry changes and their atomic administrative audit."""

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID, uuid4

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.administration import AdministrativeAudit, OwnerAuthority
from src.backend.domain.agent import Agent
from src.backend.domain.errors.registry import NodeUnavailableError, RegistryConflictError, RegistryNotFoundError
from src.backend.domain.registry import AgentRuntime, LocalInstallation, Machine, Node, RuntimeLifecycle
from src.backend.services.contracts.administrative_audit import AdministrativeAuditRepository
from src.backend.services.contracts.registry_repository import RegistryRepository
from src.backend.services.contracts.project_participation import ProjectParticipationRepository
from src.backend.services.contracts.runtime_credentials import RuntimeSessionControl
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
        *, participation: ProjectParticipationRepository | None = None,
        sessions: RuntimeSessionControl | None = None, clock: Callable[[], datetime] | None = None,
    ) -> None:
        """Retain explicitly injected storage and audit without opening resources."""
        self._repository = repository
        self._transactions = transactions
        self._audit = audit
        self._participation, self._sessions = participation, sessions
        self._clock = clock or (lambda: datetime.now(UTC))

    def _runtime(self, uid: UUID) -> AgentRuntime:
        """Lock retained administrative state in the caller's write transaction."""
        runtime = self._repository.get_runtime(uid, for_update=True)
        if runtime is None:
            raise RegistryNotFoundError(error_messages.RUNTIME_DOES_NOT_EXIST)
        return runtime

    def suspend_runtime(self, runtime_uid: UUID, *, owner: OwnerAuthority) -> RegistryView:
        """Commit suspension/audit while retaining occupancy, identity and key.

        Current PostgreSQL checks immediately deny old authority. Best-effort
        post-commit cleanup is not a condition of suspension; reactivation has a
        mandatory cleanup barrier. Repeated suspension can retry that cleanup.
        """
        with self._transactions.transaction():
            runtime = self._runtime(runtime_uid)
            updated = runtime.change_lifecycle(RuntimeLifecycle.SUSPENDED, self._clock())
            if updated != runtime:
                self._repository.save_runtime(updated)
                self._audit.append(AdministrativeAudit(uuid4(), "runtime.suspend", owner.actor,
                                                      runtime_uid, updated.lifecycle_changed_datetime))
            result = self._view()
        if self._sessions is not None:
            try:
                self._sessions.clear_runtime_authority(runtime_uid, updated.lifecycle_changed_datetime)
            except (NodeUnavailableError, RegistryConflictError):
                pass  # Persisted suspension still prohibits Runtime participation.
        return result

    def reactivate_runtime(self, runtime_uid: UUID, *, owner: OwnerAuthority) -> RegistryView:
        """Clear old Node authority, then enable only the same suspended transition.

        Missing/unavailable cleanup leaves the Runtime suspended. No SQL scope
        spans Node I/O. Repeated activation of ENABLED is a no-op that preserves
        its new Session. Retirement is terminal; fresh authentication follows.
        """
        with self._transactions.transaction(read_only=True):
            runtime = self._repository.get_runtime(runtime_uid)
            if runtime is None:
                raise RegistryNotFoundError(error_messages.RUNTIME_DOES_NOT_EXIST)
            if runtime.lifecycle is RuntimeLifecycle.ENABLED:
                return self._view()
            if runtime.lifecycle is RuntimeLifecycle.RETIRED:
                raise RegistryConflictError(error_messages.RETIRED_RUNTIME_LIFECYCLE_IS_TERMINAL)
        if self._sessions is None or runtime.lifecycle_changed_datetime is None:
            raise NodeUnavailableError(error_messages.SUSPENDED_RUNTIME_CLEANUP_IS_NOT_CONFIGURED)
        self._sessions.clear_runtime_authority(runtime_uid, runtime.lifecycle_changed_datetime)
        with self._transactions.transaction():
            current = self._runtime(runtime_uid)
            if (current.lifecycle is not RuntimeLifecycle.SUSPENDED
                    or current.lifecycle_changed_datetime != runtime.lifecycle_changed_datetime
                    or current.credential_ref != runtime.credential_ref):
                raise RegistryConflictError(error_messages.RUNTIME_CHANGED_DURING_REACTIVATION_REFRESH)
            updated = current.change_lifecycle(RuntimeLifecycle.ENABLED, self._clock())
            self._repository.save_runtime(updated)
            self._audit.append(AdministrativeAudit(uuid4(), "runtime.reactivate", owner.actor,
                                                  runtime_uid, updated.lifecycle_changed_datetime))
            return self._view()

    def retire_runtime(self, runtime_uid: UUID, *, owner: OwnerAuthority) -> RegistryView:
        """Atomically retire identity, revoke its key and close retained occupancy.

        No Agent cascade, physical deletion or Node availability is required.
        All old Session authority is denied by current lifecycle/key checks.
        """
        if self._participation is None:
            raise RegistryConflictError(error_messages.RUNTIME_RETIREMENT_PARTICIPATION_IS_NOT_CONFIGURED)
        with self._transactions.transaction():
            runtime = self._runtime(runtime_uid)
            if runtime.lifecycle is RuntimeLifecycle.RETIRED:
                return self._view()
            now = self._clock()
            if runtime.credential_ref is not None:
                credential = self._repository.get_credential(runtime.credential_ref)
                if credential is not None and credential.revoked_datetime is None:
                    self._repository.save_credential(replace(credential, revoked_datetime=now))
            assignment = self._participation.get_runtime_assignment(runtime_uid)
            if assignment is not None:
                assignment = self._participation.get_assignment(assignment.uid, for_update=True)
                if assignment is not None and assignment.active:
                    self._participation.save_assignment(assignment.release(now))
                    self._audit.append(AdministrativeAudit(uuid4(), "role.release", owner.actor, assignment.uid, now))
            updated = replace(runtime.change_lifecycle(RuntimeLifecycle.RETIRED, now), credential_ref=None)
            self._repository.save_runtime(updated)
            self._audit.append(AdministrativeAudit(uuid4(), "runtime.retire", owner.actor, runtime_uid, now))
            return self._view()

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
                raise RegistryConflictError(error_messages.LOCAL_INSTALLATION_ALREADY_EXISTS)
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
        """Create one ENABLED Runtime identity without claiming working-context readiness.

        Raises:
            RegistryNotFoundError: The logical Agent does not exist.
            RegistryConflictError: Local initialization has not completed.
            PersistenceError: Registration/audit commit cannot be confirmed.
        """
        with self._transactions.transaction():
            installation = self._repository.get_installation()
            if installation is None:
                raise RegistryConflictError(error_messages.INITIALIZE_THE_LOCAL_INSTALLATION_FIRST)
            if self._repository.get_agent(request.agent_uid) is None:
                raise RegistryNotFoundError(error_messages.AGENT_DOES_NOT_EXIST)
            runtime = AgentRuntime(uuid4(), request.agent_uid, installation.node.uid, request.name, request.integration_key)
            self._repository.add_runtime(runtime)
            self._audit.append(AdministrativeAudit(
                uuid4(), "runtime.register", owner.actor, runtime.uid, datetime.now(UTC),
            ))
            result = self._view()
        return result
