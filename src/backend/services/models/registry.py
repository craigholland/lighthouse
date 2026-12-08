"""Own validated registry commands and views, separate from native identities."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.backend.domain.agent import Agent
from src.backend.domain.registry import AgentRuntime, LocalInstallation


class LocalInstallationCreate(BaseModel):
    """Describe the Owner's local host; the application allocates both UUIDs."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    machine_name: str = Field(strict=True, min_length=1)


class AgentRegistration(BaseModel):
    """Register a logical Agent without introducing Agent lifecycle operations."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    name: str = Field(strict=True, min_length=1)
    description: str = Field(default="", strict=True)


class RuntimeRegistration(BaseModel):
    """Request a working context; Backend derives its local Node association."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    agent_uid: UUID
    name: str = Field(strict=True, min_length=1)
    integration_key: str = Field(strict=True, min_length=1)


class RegistryView(BaseModel):
    """Present administrative identity records without claiming connectivity.

    Missing installation and empty collections are legitimate empty registry
    results. Repository failure is an error, never an invented empty view.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")
    installation: LocalInstallation | None
    agents: tuple[Agent, ...]
    runtimes: tuple[AgentRuntime, ...]
