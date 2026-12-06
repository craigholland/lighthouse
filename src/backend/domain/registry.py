"""Define local installation and Runtime identities for the registry increment.

These native values establish the MVP-02 vocabulary. They do not authenticate a
Runtime, allocate a ProjectRole or imply that an integration is operational.
"""

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from src.backend.domain.errors.registry import LocalInstallationAssociationError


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
            raise LocalInstallationAssociationError("the local Node must reference the local Machine")


@dataclass(frozen=True, slots=True)
class AgentRuntime:
    """One independently participating working context, not an Agent or Session.

    Attributes:
        uid: Persistent Runtime identity, preserved on reconnect/key replacement.
        agent_uid: Logical Agent grouping; two Codex contexts can share it.
        node_uid: Node responsible for local participation.
        name: Owner-facing label, independent of ProjectRole addressing.
        integration_key: Selected integration identifier, not a capability claim.
        lifecycle: Administrative state; ENABLED alone grants no authentication.
        credential_ref: Opaque application-owned current reference, never a path.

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
