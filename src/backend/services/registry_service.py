"""Apply Registry lifecycle and association policy under existing Owner fences."""

from collections.abc import Callable
from dataclasses import replace
from typing import TypeVar
from uuid import UUID, uuid4

from src.backend.domain.agent import Agent
from src.backend.domain.agent_runtime import AgentRuntime
from src.backend.domain.errors.registry import RegistryConflictError, RegistryNotFoundError
from src.backend.domain.machine import Machine
from src.backend.domain.owner_audit import AuditActor, AuditEntry, AuditEventKind, AuditOutcome, AuditReason, AuditTarget
from src.backend.domain.registry_lifecycle import AssociationCloseReason, LifecycleAction, RegistryStatus, RuntimeStatus
from src.backend.domain.runtime_machine_association import RuntimeMachineAssociation
from src.backend.services.contracts.owner_audit_repository import OwnerAuditStore
from src.backend.services.contracts.registry_repository import RegistryRepository
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.owner_write_fence import OwnerSessionFence, OwnerWriteFence

T = TypeVar("T")


class RegistryService:
    """Make each Owner mutation and its full audit cascade one transaction."""

    def __init__(self, repo: RegistryRepository, audit: OwnerAuditStore, transactions: TransactionManager):
        """Take request-owned data capabilities sharing one transaction graph."""
        self._repo, self._audit, self._transactions = repo, audit, transactions

    def read(self, resource: str, uid: UUID | None, fence: OwnerSessionFence):
        """Read authorized metadata in a single application-owned, read-only scope."""
        control = fence.prepare_final()
        with self._transactions.transaction(read_only=True):
            fence.authority.require_in_scope(control, fence.digest, lock=False)
            match resource:
                case "agents":
                    return self._repo.agents()
                case "machines":
                    return self._repo.machines()
                case "agent" if uid is not None:
                    return self._require(self._repo.agent(uid))
                case "runtime" if uid is not None:
                    return self._require(self._repo.runtime(uid))
                case "machine" if uid is not None:
                    return self._require(self._repo.machine(uid))
                case "runtimes" if uid is not None:
                    self._require(self._repo.agent(uid))
                    return self._repo.runtimes(uid)
                case "history" if uid is not None:
                    self._require(self._repo.runtime(uid))
                    return self._repo.history(uid)
                case "machine_history" if uid is not None:
                    self._require(self._repo.machine(uid))
                    return self._repo.machine_history(uid)
            raise RegistryNotFoundError()

    def _write(self, fence: OwnerWriteFence, action: Callable[[], T]) -> T:
        """Recheck Owner before serializing registry writes, and release before failure audit."""
        try:
            control = fence.prepare_final()
            with self._transactions.transaction():
                fence.require_final(control)
                self._repo.serialize()
                result = action()
                fence.record_success(result.uid)
                return result
        except Exception as failure:
            fence.record_failure(failure)
            raise

    def _child(self, fence, kind, target, uid):
        """Append a cascade audit record without completing the one-use receipt again."""
        receipt = fence.receipt
        self._audit.append(AuditEntry(
            uuid4(), kind, AuditActor.OWNER, receipt.principal.owner_uid, target, uid,
            receipt.principal.session_uid, receipt.operation.uid, AuditOutcome.SUCCEEDED, AuditReason.COMPLETED,
        ))

    @staticmethod
    def _require(value):
        if value is None:
            raise RegistryNotFoundError()
        return value

    def _active_agent(self, uid):
        agent = self._require(self._repo.agent(uid, lock=True))
        if agent.status is not RegistryStatus.ACTIVE:
            raise RegistryConflictError()
        return agent

    @staticmethod
    def _status(current, action, *, retired_reactivation=False):
        if action is LifecycleAction.SUSPEND and current is RegistryStatus.ACTIVE:
            return RegistryStatus.SUSPENDED
        if action is LifecycleAction.RETIRE and current is not RegistryStatus.RETIRED:
            return RegistryStatus.RETIRED
        if action is LifecycleAction.REACTIVATE and (current is RegistryStatus.SUSPENDED
                or retired_reactivation and current is RegistryStatus.RETIRED):
            return RegistryStatus.ACTIVE
        raise RegistryConflictError()

    def register_agent(self, name, description, fence: OwnerWriteFence) -> Agent:
        """Register a global logical Agent without assigning any authority."""
        value = Agent(uuid4(), name, description)
        def insert():
            self._repo.add_agent(value)
            return value
        return self._write(fence, insert)

    def change_agent(self, uid, action, fence: OwnerWriteFence) -> Agent:
        """Suspend or retire children without reviving them on Agent reactivation."""
        def change():
            current = self._require(self._repo.agent(uid, lock=True))
            status = self._status(current.status, action, retired_reactivation=True)
            self._repo.set_agent(uid, status)
            if action in (LifecycleAction.SUSPEND, LifecycleAction.RETIRE):
                for runtime in self._repo.runtimes(uid, lock=True):
                    if runtime.status in (RuntimeStatus.PENDING_ENROLLMENT, RuntimeStatus.ACTIVE):
                        self._repo.set_runtime(runtime.uid, RuntimeStatus.SUSPENDED)
                        self._child(fence, AuditEventKind.RUNTIME_SUSPEND, AuditTarget.RUNTIME, runtime.uid)
            return replace(current, status=status)
        return self._write(fence, change)

    def register_runtime(self, agent_uid, name, description, fence: OwnerWriteFence) -> AgentRuntime:
        """Create only an enrollment-pending Runtime of an eligible Agent."""
        value = AgentRuntime(uuid4(), agent_uid, name, description)
        def insert():
            self._active_agent(agent_uid)
            self._repo.add_runtime(value)
            return value
        return self._write(fence, insert)

    def change_runtime(self, uid, action, fence: OwnerWriteFence) -> AgentRuntime:
        """Update participation intent without enrolling or restoring a credential."""
        def change():
            current = self._require(self._repo.runtime(uid, lock=True))
            if action is LifecycleAction.SUSPEND and current.status in (RuntimeStatus.PENDING_ENROLLMENT,
                                                                         RuntimeStatus.ACTIVE):
                status = RuntimeStatus.SUSPENDED
            elif action is LifecycleAction.REACTIVATE and current.status is RuntimeStatus.SUSPENDED:
                self._active_agent(current.agent_uid)
                status = RuntimeStatus.PENDING_ENROLLMENT
            elif action is LifecycleAction.RETIRE and current.status is not RuntimeStatus.RETIRED:
                status = RuntimeStatus.RETIRED
                previous = self._repo.open_for_runtime(uid)
                if previous is not None:
                    self._close(previous, self._repo.now(), AssociationCloseReason.RUNTIME_RETIRED)
                    self._child(fence, AuditEventKind.ASSOCIATION_CLOSE, AuditTarget.ASSOCIATION, previous.uid)
            else:
                raise RegistryConflictError()
            self._repo.set_runtime(uid, status)
            return replace(current, status=status)
        return self._write(fence, change)

    def register_machine(self, name, description, operating_system, fence: OwnerWriteFence) -> Machine:
        """Create a Machine identity from explicit metadata, not host discovery."""
        def insert():
            value = Machine(uuid4(), name, self._repo.now(), description, operating_system)
            self._repo.add_machine(value)
            return value
        return self._write(fence, insert)

    def change_machine(self, uid, action, fence: OwnerWriteFence) -> Machine:
        """Retirement closes all open associations without deleting Runtimes."""
        def change():
            current = self._require(self._repo.machine(uid, lock=True))
            status = self._status(current.status, action)
            retired_at = None
            if action is LifecycleAction.RETIRE:
                previous_intervals = self._repo.open_for_machine(uid)
                retired_at = max(self._repo.now(), current.registered_at,
                                 *(item.started_at for item in previous_intervals))
                for previous in previous_intervals:
                    self._close(previous, retired_at, AssociationCloseReason.MACHINE_RETIRED)
                    self._child(fence, AuditEventKind.ASSOCIATION_CLOSE, AuditTarget.ASSOCIATION, previous.uid)
            self._repo.set_machine(uid, status, retired_at)
            return replace(current, status=status, retired_at=retired_at)
        return self._write(fence, change)

    def _close(self, previous, instant, reason):
        end = max(instant, previous.started_at)
        self._repo.close_association(previous.uid, end, reason)
        return replace(previous, ended_at=end, close_reason=reason)

    def change_association(self, runtime_uid, machine_uid, expected_uid, fence: OwnerWriteFence):
        """Create, replace, or close only the exact association the Owner saw.

        An absent expected UID means create only. An absent destination means
        close an explicitly identified interval, including suspended identities.
        """
        def change():
            runtime = self._require(self._repo.runtime(runtime_uid, lock=True))
            previous = self._repo.open_for_runtime(runtime_uid)
            if (previous.uid if previous else None) != expected_uid:
                raise RegistryConflictError()
            if machine_uid is None:
                if previous is None:
                    raise RegistryConflictError()
                return self._close(previous, self._repo.now(), AssociationCloseReason.EXPLICIT)
            self._active_agent(runtime.agent_uid)
            machine = self._require(self._repo.machine(machine_uid, lock=True))
            if (runtime.status not in (RuntimeStatus.PENDING_ENROLLMENT, RuntimeStatus.ACTIVE)
                    or machine.status is not RegistryStatus.ACTIVE
                    or previous is not None and previous.machine_uid == machine_uid):
                raise RegistryConflictError()
            instant = self._repo.now()
            if previous is not None:
                ended = self._close(previous, instant, AssociationCloseReason.REASSIGNED)
                instant = ended.ended_at
                self._child(fence, AuditEventKind.ASSOCIATION_CLOSE, AuditTarget.ASSOCIATION, previous.uid)
            result = RuntimeMachineAssociation(uuid4(), runtime_uid, machine_uid, instant)
            self._repo.add_association(result)
            return result
        return self._write(fence, change)
