"""Apply Registry lifecycle and association policy under existing Owner fences."""

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from typing import TypeVar
from uuid import UUID, uuid4

from pydantic import ValidationError

from src.backend.domain.agent import Agent
from src.backend.domain.agent_runtime import AgentRuntime
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.registry import RegistryConflictError, RegistryNotFoundError
from src.backend.domain.machine import Machine
from src.backend.domain.owner_audit import AuditActor, AuditEntry, AuditEventKind, AuditOutcome, AuditReason, AuditTarget
from src.backend.domain.registry_lifecycle import AssociationCloseReason, LifecycleAction, RegistryStatus, RuntimeStatus
from src.backend.domain.runtime_machine_association import RuntimeMachineAssociation
from src.backend.services.contracts.owner_audit_repository import OwnerAuditStore
from src.backend.services.contracts.registry_repository import RegistryRepository
from src.backend.services.contracts.transaction import TransactionManager
from src.backend.services.models.registry import (
    AgentView, AssociateMachine, AssociationView, CloseAssociation, LifecycleChange,
    MachineAssociationView, MachineView, RegisterIdentity, RegisterMachine, RegisterRuntime,
    RegistryModel, RegistryRead, RegistryTarget, RuntimeView,
)
from src.backend.services.owner_write_fence import OwnerSessionFence, OwnerWriteFence

T = TypeVar("T")
View = TypeVar("View", AgentView, RuntimeView, MachineView, AssociationView)
Representation = TypeVar("Representation", bound=RegistryModel)
type RegistryReadResult = (
    AgentView | RuntimeView | MachineView |
    tuple[AgentView, ...] | tuple[RuntimeView, ...] | tuple[MachineView, ...] |
    tuple[AssociationView, ...] | tuple[MachineAssociationView, ...]
)


def _view(model: type[Representation], value: object) -> Representation:
    """Validate native data before it can leave the application boundary.

    Raises:
        PersistenceError: The repository or policy produced an invalid representation.
    """
    try:
        return model.model_validate(value)
    except ValidationError:
        raise PersistenceError() from None


class RegistryService:
    """Validate Registry commands and project native records within shared Owner scopes.

    Each write accepts an already admitted fence for the exact command. A
    ValidationError rejects malformed input without committing a mutation;
    PersistenceError signals unavailable storage, invalid stored/result data or
    an unconfirmed commit. Owner authorization, recovery and held-operation
    failures propagate unchanged. No operation replays the admission.
    """

    def __init__(self, repo: RegistryRepository, audit: OwnerAuditStore, transactions: TransactionManager) -> None:
        """Take request-owned data capabilities sharing one transaction graph."""
        self._repo, self._audit, self._transactions = repo, audit, transactions

    def read(self, request: RegistryRead, fence: OwnerSessionFence) -> RegistryReadResult:
        """Return validated metadata in one authorized read-only scope.

        Args:
            request: Global inventory or exact identity and related inventory.
            fence: Existing Owner session authority, without idle extension.

        Returns:
            A frozen service view, or a tuple of views for inventory and history.

        Raises:
            RegistryNotFoundError: The requested record or parent is absent.
            PersistenceError: Storage or the resulting representation is invalid.
        """
        query = RegistryRead.model_validate(request)
        control = fence.prepare_final()
        with self._transactions.transaction(read_only=True):
            fence.authority.require_in_scope(control, fence.digest, lock=False)
            uid = query.uid
            match query.resource:
                case "agents":
                    return tuple(_view(AgentView, value) for value in self._repo.agents())
                case "machines":
                    return tuple(_view(MachineView, value) for value in self._repo.machines())
                case "agent" if uid is not None:
                    return _view(AgentView, self._require(self._repo.agent(uid)))
                case "runtime" if uid is not None:
                    return _view(RuntimeView, self._require(self._repo.runtime(uid)))
                case "machine" if uid is not None:
                    return _view(MachineView, self._require(self._repo.machine(uid)))
                case "runtimes" if uid is not None:
                    self._require(self._repo.agent(uid))
                    return tuple(_view(RuntimeView, value) for value in self._repo.runtimes(uid))
                case "history" if uid is not None:
                    self._require(self._repo.runtime(uid))
                    return tuple(_view(AssociationView, value) for value in self._repo.history(uid))
                case "machine_history" if uid is not None:
                    self._require(self._repo.machine(uid))
                    return tuple(
                        _view(MachineAssociationView, {"association": interval, "runtime": runtime})
                        for interval, runtime in self._repo.machine_history(uid)
                    )
            raise RegistryNotFoundError()

    def _write(
        self, fence: OwnerWriteFence, model: type[View],
        action: Callable[[], Agent | AgentRuntime | Machine | RuntimeMachineAssociation],
    ) -> View:
        """Authorize, mutate and validate the result before completing the receipt.

        Any failure rolls back both policy changes and child audit before the
        inherited failure accounting runs. An unconfirmed commit is not retried.
        """
        try:
            control = fence.prepare_final()
            with self._transactions.transaction():
                fence.require_final(control)
                self._repo.serialize()
                # The same Owner locks are already held. Recheck their time-bound
                # authority after potentially waiting for Registry serialization.
                fence.require_final(control)
                result = _view(model, action())
                # Row waits during a lifecycle cascade must not extend the grant.
                fence.require_final(control)
                fence.record_success(result.uid)
                return result
        except Exception as failure:
            fence.record_failure(failure)
            raise

    def _child(self, fence: OwnerWriteFence, kind: AuditEventKind, target: AuditTarget, uid: UUID) -> None:
        """Append a cascade audit record without completing the one-use receipt again."""
        receipt = fence.receipt
        self._audit.append(AuditEntry(
            uuid4(), kind, AuditActor.OWNER, receipt.principal.owner_uid, target, uid,
            receipt.principal.session_uid, receipt.operation.uid, AuditOutcome.SUCCEEDED, AuditReason.COMPLETED,
        ))

    @staticmethod
    def _require(value: T | None) -> T:
        """Require a repository value rather than fabricating a missing identity.

        Raises:
            RegistryNotFoundError: The requested value is absent.
        """
        if value is None:
            raise RegistryNotFoundError()
        return value

    def _active_agent(self, uid: UUID) -> Agent:
        """Lock the parent Agent after Registry serialization and confirm eligibility.

        Raises:
            RegistryNotFoundError: The Agent does not exist.
            RegistryConflictError: The Agent is not active.
        """
        agent = self._require(self._repo.agent(uid, lock=True))
        if agent.status is not RegistryStatus.ACTIVE:
            raise RegistryConflictError()
        return agent

    @staticmethod
    def _status(
        current: RegistryStatus, action: LifecycleAction, *, retired_reactivation: bool = False,
    ) -> RegistryStatus:
        """Resolve the requested Agent or Machine lifecycle edge without side effects.

        Raises:
            RegistryConflictError: The edge is invalid; only Agents allow explicit retired reactivation.
        """
        if action is LifecycleAction.SUSPEND and current is RegistryStatus.ACTIVE:
            return RegistryStatus.SUSPENDED
        if action is LifecycleAction.RETIRE and current is not RegistryStatus.RETIRED:
            return RegistryStatus.RETIRED
        if action is LifecycleAction.REACTIVATE and (current is RegistryStatus.SUSPENDED
                or retired_reactivation and current is RegistryStatus.RETIRED):
            return RegistryStatus.ACTIVE
        raise RegistryConflictError()

    def register_agent(self, request: RegisterIdentity, fence: OwnerWriteFence) -> AgentView:
        """Register a global logical Agent without assigning any authority.

        Args:
            request: Bounded logical Agent metadata.
            fence: Existing fresh Owner claim for this exact write.

        Returns:
            A validated Agent view; invalid metadata cannot commit.
        """
        def insert() -> Agent:
            """Validate the command, then insert a fresh native Agent."""
            data = RegisterIdentity.model_validate(request)
            value = Agent(uuid4(), data.name, data.description)
            self._repo.add_agent(value)
            return value

        return self._write(fence, AgentView, insert)

    def change_agent(self, request: LifecycleChange, fence: OwnerWriteFence) -> AgentView:
        """Suspend or retire children without reviving them on Agent reactivation.

        Args:
            request: Exact Agent UID and the requested lifecycle edge.
            fence: Existing fresh Owner claim for this exact write.

        Returns:
            Validated Agent metadata after the lifecycle change.

        Raises:
            RegistryNotFoundError: The target identity is absent.
            RegistryConflictError: The requested lifecycle edge is not permitted.
        """
        def change() -> Agent:
            """Record the new status and audit every suspended child in the same transaction."""
            data = LifecycleChange.model_validate(request)
            uid, action = data.uid, data.action
            current = self._require(self._repo.agent(uid, lock=True))
            status = self._status(current.status, action, retired_reactivation=True)
            self._repo.set_agent(uid, status)
            if action in (LifecycleAction.SUSPEND, LifecycleAction.RETIRE):
                runtimes = self._repo.runtimes(uid, lock=True)
                instant = self._repo.now()
                for runtime in runtimes:
                    if runtime.status is not RuntimeStatus.RETIRED:
                        self._repo.interrupt_runtime(
                            runtime.uid, instant, reason=f"agent_{status.value}",
                            revoke_key=action is LifecycleAction.RETIRE,
                        )
                    if runtime.status in (RuntimeStatus.PENDING_ENROLLMENT, RuntimeStatus.ACTIVE):
                        self._repo.set_runtime(runtime.uid, RuntimeStatus.SUSPENDED)
                        self._child(fence, AuditEventKind.RUNTIME_SUSPEND, AuditTarget.RUNTIME, runtime.uid)
            return replace(current, status=status)

        return self._write(fence, AgentView, change)

    def register_runtime(self, request: RegisterRuntime, fence: OwnerWriteFence) -> RuntimeView:
        """Create only an enrollment-pending Runtime of an eligible Agent.

        Args:
            request: Runtime metadata and its permanent parent Agent UID.
            fence: Existing fresh Owner claim for this exact write.

        Returns:
            A validated Runtime view with the unchanged parent UID.

        Raises:
            RegistryNotFoundError: The parent Agent is missing.
            RegistryConflictError: The parent Agent is not active.
        """
        def insert() -> AgentRuntime:
            """Check the validated parent under lock and insert its native Runtime."""
            data = RegisterRuntime.model_validate(request)
            self._active_agent(data.agent_uid)
            value = AgentRuntime(uuid4(), data.agent_uid, data.name, data.description)
            self._repo.add_runtime(value)
            return value

        return self._write(fence, RuntimeView, insert)

    def change_runtime(self, request: LifecycleChange, fence: OwnerWriteFence) -> RuntimeView:
        """Update participation intent without enrolling or restoring a terminated Session.

        Args:
            request: Exact Runtime UID and the requested lifecycle edge.
            fence: Existing fresh Owner claim for this exact write.

        Returns:
            Validated Runtime metadata after the lifecycle change.

        Raises:
            RegistryNotFoundError: The target identity is absent.
            RegistryConflictError: The requested lifecycle edge is not permitted.
        """
        def change() -> AgentRuntime:
            """Apply the requested edge and close any open interval on retirement."""
            data = LifecycleChange.model_validate(request)
            uid, action = data.uid, data.action
            current = self._require(self._repo.runtime(uid, lock=True))
            if action is LifecycleAction.SUSPEND and current.status in (RuntimeStatus.PENDING_ENROLLMENT,
                                                                         RuntimeStatus.ACTIVE):
                status = RuntimeStatus.SUSPENDED
            elif action is LifecycleAction.REACTIVATE and current.status is RuntimeStatus.SUSPENDED:
                self._active_agent(current.agent_uid)
                if self._repo.can_reactivate_runtime(uid, fence.receipt.principal.authority_epoch):
                    status = RuntimeStatus.ACTIVE
                else:
                    status = RuntimeStatus.PENDING_ENROLLMENT
                    if self._repo.has_enrolled_key(uid):
                        self._repo.interrupt_runtime(
                            uid, self._repo.now(), reason="runtime_ineligible", revoke_key=True,
                        )
            elif action is LifecycleAction.RETIRE and current.status is not RuntimeStatus.RETIRED:
                status = RuntimeStatus.RETIRED
                previous = self._repo.open_for_runtime(uid)
                if previous is not None:
                    self._close(previous, self._repo.now(), AssociationCloseReason.RUNTIME_RETIRED)
                    self._child(fence, AuditEventKind.ASSOCIATION_CLOSE, AuditTarget.ASSOCIATION, previous.uid)
            else:
                raise RegistryConflictError()
            if action in (LifecycleAction.SUSPEND, LifecycleAction.RETIRE):
                self._repo.interrupt_runtime(
                    uid, self._repo.now(), reason=f"runtime_{status.value}", revoke_key=action is LifecycleAction.RETIRE,
                )
            self._repo.set_runtime(uid, status)
            return replace(current, status=status)

        return self._write(fence, RuntimeView, change)

    def register_machine(self, request: RegisterMachine, fence: OwnerWriteFence) -> MachineView:
        """Create a Machine identity from explicit metadata, not host discovery.

        Args:
            request: Machine metadata, including optional descriptive OS information.
            fence: Existing fresh Owner claim for this exact write.

        Returns:
            A validated Machine view with its database registration timestamp.
        """
        def insert() -> Machine:
            """Validate metadata and record the database's registration time."""
            data = RegisterMachine.model_validate(request)
            value = Machine(uuid4(), data.name, self._repo.now(), data.description, data.operating_system)
            self._repo.add_machine(value)
            return value

        return self._write(fence, MachineView, insert)

    def change_machine(self, request: LifecycleChange, fence: OwnerWriteFence) -> MachineView:
        """Retirement closes all open associations without deleting Runtimes.

        Args:
            request: Exact Machine UID and the requested lifecycle edge.
            fence: Existing fresh Owner claim for this exact write.

        Returns:
            Validated Machine metadata after the lifecycle change.

        Raises:
            RegistryNotFoundError: The target identity is absent.
            RegistryConflictError: The requested lifecycle edge is not permitted.
        """
        def change() -> Machine:
            """Use one coherent retirement instant for the Machine and its closed intervals."""
            data = LifecycleChange.model_validate(request)
            uid, action = data.uid, data.action
            current = self._require(self._repo.machine(uid, lock=True))
            status = self._status(current.status, action)
            retired_at = None
            if action in (LifecycleAction.SUSPEND, LifecycleAction.RETIRE):
                retiring = action is LifecycleAction.RETIRE
                previous_intervals = self._repo.open_for_machine(uid)
                associated = tuple(
                    (previous, self._require(self._repo.runtime(previous.runtime_uid, lock=True)))
                    for previous in previous_intervals
                )
                instant = max(self._repo.now(), current.registered_at, *(p.started_at for p in previous_intervals))
                self._repo.interrupt_machine_pending(uid, instant, revoke_certificates=retiring)
                for previous, runtime in associated:
                    self._repo.interrupt_runtime(
                        runtime.uid, instant, reason=f"machine_{status.value}", revoke_key=retiring,
                    )
                    if retiring:
                        self._close(previous, instant, AssociationCloseReason.MACHINE_RETIRED)
                        if runtime.status is RuntimeStatus.ACTIVE:
                            self._repo.set_runtime(runtime.uid, RuntimeStatus.PENDING_ENROLLMENT)
                        self._child(fence, AuditEventKind.ASSOCIATION_CLOSE, AuditTarget.ASSOCIATION, previous.uid)
                if retiring:
                    retired_at = instant
            self._repo.set_machine(uid, status, retired_at)
            return replace(current, status=status, retired_at=retired_at)

        return self._write(fence, MachineView, change)

    def _close(
        self, previous: RuntimeMachineAssociation, instant: datetime, reason: AssociationCloseReason,
    ) -> RuntimeMachineAssociation:
        """Close by exact identity without backdating earlier than the recorded start."""
        end = max(instant, previous.started_at)
        self._repo.close_association(previous.uid, end, reason)
        return replace(previous, ended_at=end, close_reason=reason)

    def change_association(
        self, target: RegistryTarget, request: AssociateMachine | CloseAssociation, fence: OwnerWriteFence,
    ) -> AssociationView:
        """Create, replace, or close only the exact association the Owner saw.

        An association command without an expected UID means create only.
        A close command explicitly identifies an interval, even for suspended identities.

        Args:
            target: The exact Runtime whose intervals may change.
            request: New destination and optional predecessor, or an explicit close.
            fence: Existing fresh Owner claim for this exact write.

        Returns:
            The validated new interval, or the ended interval for explicit closure.

        Raises:
            RegistryConflictError: The seen interval is stale or identities are ineligible.
            RegistryNotFoundError: A referenced Runtime, Agent or Machine is absent.
        """
        def change() -> RuntimeMachineAssociation:
            """Recheck the open interval under lock and apply just the requested change."""
            runtime_uid = RegistryTarget.model_validate(target).uid
            if isinstance(request, CloseAssociation):
                machine_uid = None
                expected_uid = CloseAssociation.model_validate(request).expected_uid
            else:
                data = AssociateMachine.model_validate(request)
                machine_uid, expected_uid = data.machine_uid, data.expected_uid
            runtime = self._require(self._repo.runtime(runtime_uid, lock=True))
            previous = self._repo.open_for_runtime(runtime_uid)
            if (previous.uid if previous else None) != expected_uid:
                raise RegistryConflictError()
            if machine_uid is None:
                if previous is None:
                    raise RegistryConflictError()
                instant = self._repo.now()
                self._repo.interrupt_runtime(runtime_uid, instant, reason="association_closed", revoke_key=True)
                if runtime.status is RuntimeStatus.ACTIVE:
                    self._repo.set_runtime(runtime_uid, RuntimeStatus.PENDING_ENROLLMENT)
                return self._close(previous, instant, AssociationCloseReason.EXPLICIT)
            self._active_agent(runtime.agent_uid)
            machine = self._require(self._repo.machine(machine_uid, lock=True))
            if (runtime.status not in (RuntimeStatus.PENDING_ENROLLMENT, RuntimeStatus.ACTIVE)
                    or machine.status is not RegistryStatus.ACTIVE
                    or previous is not None and previous.machine_uid == machine_uid):
                raise RegistryConflictError()
            instant = self._repo.now()
            if previous is not None:
                if self._repo.has_enrolled_key(runtime_uid):
                    raise RegistryConflictError()
                instant = max(instant, previous.started_at)
                self._repo.interrupt_runtime(runtime_uid, instant, reason="association_reassigned", revoke_key=True)
                self._close(previous, instant, AssociationCloseReason.REASSIGNED)
                self._child(fence, AuditEventKind.ASSOCIATION_CLOSE, AuditTarget.ASSOCIATION, previous.uid)
            result = RuntimeMachineAssociation(uuid4(), runtime_uid, machine_uid, instant)
            self._repo.add_association(result)
            return result

        return self._write(fence, AssociationView, change)
