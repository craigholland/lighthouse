"""Represent a globally registered execution responsibility."""

from dataclasses import dataclass
from uuid import UUID

from src.backend.domain.registry_lifecycle import RuntimeStatus


@dataclass(frozen=True, slots=True)
class AgentRuntime:
    """A distinct Runtime of one Agent, without provider, trust or presence authority.

    Attributes:
        uid: Independent Lighthouse identity.
        agent_uid: Immutable logical parent Agent.
        name: Owner-supplied display label.
        description: Owner-supplied descriptive text.
        status: Registry lifecycle; new records await enrollment.
    """

    uid: UUID
    agent_uid: UUID
    name: str
    description: str = ""
    status: RuntimeStatus = RuntimeStatus.PENDING_ENROLLMENT
