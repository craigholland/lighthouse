"""Define Registry persistence consumed by the application, without ORM types."""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from src.backend.domain.agent import Agent
from src.backend.domain.agent_runtime import AgentRuntime
from src.backend.domain.machine import Machine
from src.backend.domain.registry_lifecycle import AssociationCloseReason, RegistryStatus, RuntimeStatus
from src.backend.domain.runtime_machine_association import RuntimeMachineAssociation


class RegistryRepository(Protocol):
    """Share native Registry persistence within the application's transaction graph.

    Enter an explicit scope before every call. Reads may use read-only scopes.
    Locking reads and all mutations require a write scope: take the inherited
    Owner fence locks, then serialize Registry writes, then lock Registry rows.
    Repositories never open or commit an independent transaction, perform business
    authorization, add audit, or retry. The caller coordinates all of those
    decisions with the shared transaction and Owner receipt.

    Raises:
        RuntimeError: Repository invoked outside an explicit transaction.
        PersistenceError: A database operation fails, including constraints.
            Missing read results are values, not operational failures. The
            application owns not-found/conflict decisions; an unconfirmed outer
            commit must be reconciled, not retried.
    """

    def serialize(self) -> None:
        """Acquire the Registry transaction lock after the inherited Owner locks.

        Only use in the mutation scope, before any Registry row lock or write.
        The lock is transaction-scoped and released on outer scope exit.
        """
        ...

    def agents(self) -> tuple[Agent, ...]:
        """Return native Agents in stable UID order, or an empty tuple."""
        ...

    def agent(self, uid: UUID, *, lock: bool = False) -> Agent | None:
        """Read one native Agent; return None if the UID does not exist.

        Args:
            uid: Exact immutable Agent identity.
            lock: Take an update lock only in a serialized write scope.
        """
        ...

    def add_agent(self, value: Agent) -> None:
        """Insert a new native Agent with its application-generated UID.

        An existing UID is never overwritten; a duplicate is a persistence failure.
        """
        ...

    def set_agent(self, uid: UUID, status: RegistryStatus) -> None:
        """Set only the lifecycle of a previously locked, existing Agent.

        The caller validates the transition and owns any Runtime cascade and audit.
        """
        ...

    def runtimes(self, agent_uid: UUID, *, lock: bool = False) -> tuple[AgentRuntime, ...]:
        """Return the Agent's native Runtimes in UID order, or an empty tuple.

        Args:
            agent_uid: Immutable parent reference; this does not check parent existence.
            lock: Lock child rows in UID order only in a serialized write scope.
        """
        ...

    def runtime(self, uid: UUID, *, lock: bool = False) -> AgentRuntime | None:
        """Read a native Runtime by exact UID; return None if it does not exist.

        Args:
            uid: Exact immutable Runtime identity.
            lock: Take an update lock only in a serialized write scope.
        """
        ...

    def add_runtime(self, value: AgentRuntime) -> None:
        """Insert a new native Runtime with a permanent parent reference.

        The caller confirms parent eligibility; missing parent or duplicate UID fails
        as a persistence error rather than overwriting existing state.
        """
        ...

    def set_runtime(self, uid: UUID, status: RuntimeStatus) -> None:
        """Set only the lifecycle of a previously locked, existing Runtime.

        The caller validates the transition; this never changes the parent or enrolls it.
        """
        ...

    def machines(self) -> tuple[Machine, ...]:
        """Return native Machines in stable UID order, or an empty tuple."""
        ...

    def machine(self, uid: UUID, *, lock: bool = False) -> Machine | None:
        """Read a native Machine by exact UID; return None if it does not exist.

        Args:
            uid: Exact immutable Machine identity.
            lock: Take an update lock only in a serialized write scope.
        """
        ...

    def add_machine(self, value: Machine) -> None:
        """Insert native Machine metadata with its independent UID and registration time.

        Registration does not discover a host or grant network or execution trust.
        """
        ...

    def set_machine(self, uid: UUID, status: RegistryStatus, retired_at: datetime | None) -> None:
        """Set lifecycle and retirement time on a previously locked, existing Machine.

        The caller closes open associations on retirement and never rewrites registration.
        """
        ...

    def history(self, runtime_uid: UUID) -> tuple[RuntimeMachineAssociation, ...]:
        """Return current and closed Runtime intervals, newest start first, UID breaks ties.

        An empty tuple does not distinguish a missing Runtime from one with no history.
        """
        ...

    def machine_history(self, machine_uid: UUID) -> tuple[tuple[RuntimeMachineAssociation, AgentRuntime], ...]:
        """Return Machine intervals paired with current native Runtime metadata.

        Order by newest start first, with UID as tie breaker; no rows is an empty tuple.
        The Runtime metadata is not reconstructed as of the interval's historical time.
        """
        ...

    def open_for_runtime(self, runtime_uid: UUID) -> RuntimeMachineAssociation | None:
        """Lock the one open interval for this Runtime, or return None if absent.

        Only call within a serialized write scope.
        """
        ...

    def open_for_machine(self, machine_uid: UUID) -> tuple[RuntimeMachineAssociation, ...]:
        """Lock open intervals for this Machine in UID order within a serialized write scope.

        Return an empty tuple if none are open.
        """
        ...

    def now(self) -> datetime:
        """Return the database clock instant as an aware UTC datetime in this scope."""
        ...

    def add_association(self, value: RuntimeMachineAssociation) -> None:
        """Immediately insert one new open interval with its own immutable UID.

        The database rejects a second open interval for the same Runtime. A replacement
        must close its predecessor in the same transaction before calling this method.
        """
        ...

    def close_association(self, uid: UUID, instant: datetime, reason: AssociationCloseReason) -> None:
        """Immediately and irreversibly end a previously locked, open interval.

        Args:
            uid: Existing open interval; never reuse it as a new association.
            instant: Aware UTC end at or after the recorded start.
            reason: Explicit lifecycle, replacement or Owner close reason.

        Do not edit the identity, relationships or start time. The database rejects
        an update of an already closed interval. A missing UID is outside this
        operation's preconditions and is not detected here.
        """
        ...

    def has_enrolled_key(self, runtime_uid: UUID) -> bool:
        """Check the current active key slot, including keys held by suspension."""
        ...

    def can_reactivate_runtime(self, runtime_uid: UUID, epoch: int) -> bool:
        """Check retained, nonretired current-epoch key, open association and usable Machine."""
        ...

    def interrupt_runtime(self, uid: UUID, instant: datetime, *, reason: str, revoke_key: bool) -> None:
        """Fence a Runtime, end its Sessions and pending work, and retire selected keys.

        Require the Registry write lock and caller-owned transaction. Preserve
        all historical records. A suspension retains a previously active key;
        historical and candidate keys never return to eligibility.
        """
        ...

    def interrupt_machine_pending(self, uid: UUID, instant: datetime, *, revoke_certificates: bool) -> None:
        """End pending work bound to the Machine, even for a Runtime based elsewhere.

        This does not fence unrelated source Sessions. The caller separately
        interrupts Runtimes with an open association to this Machine.
        """
        ...

    def revoke_runtime_key(self, uid: UUID, epoch: int) -> bool:
        """Permanently revoke a current-epoch key, fencing only dependent authority."""
        ...

    def revoke_machine_certificate(self, uid: UUID, epoch: int) -> bool:
        """Revoke exact application authority, without asserting network revocation."""
        ...
