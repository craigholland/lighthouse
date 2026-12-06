"""Own Runtime authentication/presence values independently of MCP connections."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from src.backend.domain.node_status import NodeAvailability
from src.backend.domain.registry import AgentRuntime, Node, RuntimeLifecycle
from src.backend.domain.runtime_credential import RuntimeCredential


class ConnectionState(StrEnum):
    """Connectivity, independent of administrative eligibility or Agent work."""

    CONNECTED = "CONNECTED"
    DISCONNECTING = "DISCONNECTING"
    DISCONNECTED = "DISCONNECTED"


@dataclass(frozen=True, slots=True)
class NodeConfiguration:
    """Persisted local identity and Owner intent; no new persistent identity."""

    node: Node
    desired_mode: NodeAvailability


@dataclass(frozen=True, slots=True)
class RuntimeAuthority:
    """A current PostgreSQL projection, not a cached second authority source."""

    runtime: AgentRuntime
    credential: RuntimeCredential | None

    def permits(self, node_uid: UUID, credential_uid: UUID | None = None) -> bool:
        """Evaluate current participation for this Node and optionally an exact key."""
        return (
            self.runtime.node_uid == node_uid
            and self.runtime.lifecycle is RuntimeLifecycle.ENABLED
            and self.credential is not None
            and self.runtime.credential_ref == self.credential.uid
            and self.credential.runtime_uid == self.runtime.uid
            and self.credential.revoked_datetime is None
            and (credential_uid is None or self.credential.uid == credential_uid)
        )


@dataclass(frozen=True, slots=True)
class RuntimeChallenge:
    """One-use Redis challenge; integrations sign the exact payload bytes."""

    uid: UUID
    runtime_uid: UUID
    credential_uid: UUID
    payload: bytes
    expires_datetime: datetime


@dataclass(frozen=True, slots=True)
class RuntimeSession:
    """Transient current Session, never a PostgreSQL entity or MCP session ID.

    Token is an opaque bearer secret and is excluded from repr. Redis adapters
    compare it deterministically; replacements/expiry cannot revive old tokens.
    """

    runtime_uid: UUID
    credential_uid: UUID
    token: str = field(repr=False)
    expires_datetime: datetime
    connection_state: ConnectionState = ConnectionState.CONNECTED

    def valid_at(self, now: datetime) -> bool:
        """Require a timely Session; disconnect intention does not grant extra time."""
        return self.connection_state is not ConnectionState.DISCONNECTED and self.expires_datetime > now
