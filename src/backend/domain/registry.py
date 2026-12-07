"""Define local installation and Runtime identities for the registry increment.

These native values establish the MVP-02 vocabulary. They do not authenticate a
Runtime, allocate a ProjectRole or imply that an integration is operational.
"""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.registry import LocalInstallationAssociationError, RegistryConflictError


class RuntimeLifecycle(StrEnum):
    """Administrative participation, independent of connection and observation."""

    ENABLED = "ENABLED"
    SUSPENDED = "SUSPENDED"
    RETIRED = "RETIRED"


@dataclass(frozen=True, slots=True)
class Machine:
    """A stable Owner-host identity, unrelated to IP address or container ID.

    Attributes:
        uid: Application-generated UUID retained across ordinary restarts.
        name: Owner-facing display label; it is not identity or authentication.
    """

    uid: UUID
    name: str


@dataclass(frozen=True, slots=True)
class Node:
    """The local communications component associated with one Machine.

    Attributes:
        uid: Stable application-generated Node identity.
        machine_uid: Host identity; container recreation does not change it.
    """

    uid: UUID
    machine_uid: UUID


@dataclass(frozen=True, slots=True)
class LocalInstallation:
    """A value grouping the single MVP Machine and Node, without another UID.

    Construction and reconstitution require the Node to reference this Machine.
    Registration generates the two entity UUIDs; this value never generates them.
    """

    machine: Machine
    node: Node

    def __post_init__(self) -> None:
        """Reject a mismatched local association before it crosses a boundary."""
        if self.node.machine_uid != self.machine.uid:
            raise LocalInstallationAssociationError(error_messages.THE_LOCAL_NODE_MUST_REFERENCE_THE_LOCAL_MACHINE)


@dataclass(frozen=True, slots=True)
class AgentRuntime:
    """One persistent Runtime identity, independent of host context and Session.

    Attributes:
        uid: Persistent Runtime identity, preserved on reconnect/key replacement.
        agent_uid: Logical Agent grouping; two Codex contexts can share it.
        node_uid: Node responsible for local participation.
        name: Owner-facing label, independent of ProjectRole addressing.
        integration_key: Selected integration identifier, not a capability claim.
        lifecycle: Administrative state; ENABLED alone grants no authentication.
        credential_ref: Opaque application-owned current reference, never a path.
        lifecycle_changed_datetime: Last administrative transition, used to reject
            a stale reactivation after external Node I/O; not a Session identity.

    Lifecycle operations, credential provisioning and persistence are completed
    by their owning MVP-02/06 contracts. This definition contains no key material.
    """

    uid: UUID
    agent_uid: UUID
    node_uid: UUID
    name: str
    integration_key: str
    lifecycle: RuntimeLifecycle = RuntimeLifecycle.ENABLED
    credential_ref: UUID | None = None
    lifecycle_changed_datetime: datetime | None = None

    def change_lifecycle(self, state: RuntimeLifecycle, when: datetime) -> "AgentRuntime":
        """Apply an idempotent transition; retirement is terminal and identity stays.

        Suspension preserves credential and occupancy. Retirement's credential
        revocation and assignment closure are atomic Service responsibilities.
        Reactivation also requires confirmed Node cleanup before this transition.
        """
        if self.lifecycle is state:
            return self
        if self.lifecycle is RuntimeLifecycle.RETIRED:
            raise RegistryConflictError(error_messages.RETIRED_RUNTIME_LIFECYCLE_IS_TERMINAL)
        if when.tzinfo is None or when.utcoffset() != timedelta(0):
            raise RegistryConflictError(error_messages.LIFECYCLE_TRANSITION_REQUIRES_TIMEZONE_AWARE_UTC)
        if self.lifecycle_changed_datetime is not None and when <= self.lifecycle_changed_datetime:
            raise RegistryConflictError(error_messages.LIFECYCLE_TRANSITION_CLOCK_MUST_ADVANCE)
        return replace(self, lifecycle=state, lifecycle_changed_datetime=when)
