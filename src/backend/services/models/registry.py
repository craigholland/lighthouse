"""Expose bounded Registry representations without leaking persistence types."""

from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator, model_validator

from src.backend.domain.registry_lifecycle import AssociationCloseReason, LifecycleAction, RegistryStatus, RuntimeStatus


class RegistryModel(BaseModel):
    """Frozen service representation with no undeclared caller fields."""

    model_config = ConfigDict(extra="forbid", frozen=True, from_attributes=True, revalidate_instances="always")


class RegisterIdentity(RegistryModel):
    """Require bounded names and optional descriptions."""

    name: Annotated[str, Field(strict=True, min_length=1, max_length=120)]
    description: Annotated[str, Field(strict=True, max_length=1000)] = ""

    @field_validator("name")
    @classmethod
    def meaningful_name(cls, name: str) -> str:
        """Require deliberate nonblank naming without normalizing accepted input."""
        if name != name.strip() or any(ord(c) < 32 for c in name):
            raise ValueError("Enter a nonblank display name")
        return name


class RegisterMachine(RegisterIdentity):
    """Keep descriptive OS metadata separate from identity and trust."""

    operating_system: Annotated[str, Field(strict=True, max_length=120)] = ""


class LifecycleRequest(RegistryModel):
    """An explicit lifecycle path takes an empty JSON object."""


def canonical_uid(value: str) -> UUID:
    """Validate exact lowercase canonical nonzero UUID syntax."""
    if not isinstance(value, str):
        raise ValueError("Invalid Registry identity")
    uid = UUID(value)
    if str(uid) != value or uid.int == 0:
        raise ValueError("Invalid Registry identity")
    return uid


def _registry_uid(value: object) -> UUID:
    """Accept native nonzero UUIDs or exact canonical text.

    Raises:
        ValueError: The value is nil, malformed or a noncanonical spelling.
    """
    if isinstance(value, UUID):
        if value.int != 0:
            return value
        raise ValueError("Invalid Registry identity")
    if isinstance(value, str):
        return canonical_uid(value)
    raise ValueError("Invalid Registry identity")


RegistryUid = Annotated[UUID, BeforeValidator(_registry_uid)]
RegistryResource = Literal[
    "agents", "machines", "agent", "runtime", "machine", "runtimes", "history", "machine_history"
]


class RegistryRead(RegistryModel):
    """Select a backed Registry read; only global inventories omit the UID."""

    resource: RegistryResource
    uid: RegistryUid | None = None

    @model_validator(mode="after")
    def exact_target(self) -> Self:
        """Reject missing object UIDs and UIDs on global inventories."""
        if (self.uid is None) != (self.resource in ("agents", "machines")):
            raise ValueError("Invalid Registry read target")
        return self


class RegistryTarget(RegistryModel):
    """Bind a command to a nonzero Lighthouse identity."""

    uid: RegistryUid


class LifecycleChange(RegistryTarget):
    """Bind an explicit lifecycle action to its exact target UID."""

    action: LifecycleAction


class RegisterRuntime(RegisterIdentity):
    """Register descriptive metadata under one immutable parent Agent UID."""

    agent_uid: RegistryUid


class AssociateMachine(RegistryModel):
    """Bind the exact destination and optional old interval to the request."""

    machine_uid: RegistryUid
    expected_uid: RegistryUid | None = None


class CloseAssociation(RegistryModel):
    """Close a known open interval without selecting another Machine."""

    expected_uid: RegistryUid


class AgentView(RegisterIdentity):
    """Safe Agent metadata and lifecycle."""

    uid: RegistryUid
    status: RegistryStatus


class RuntimeView(RegisterIdentity):
    """Safe Runtime metadata, immutable parent and lifecycle."""

    uid: RegistryUid
    agent_uid: RegistryUid
    status: RuntimeStatus


class MachineView(RegisterMachine):
    """Safe Machine metadata and lifecycle, not certificate or trust status."""

    uid: RegistryUid
    status: RegistryStatus
    registered_at: datetime
    retired_at: datetime | None


class AssociationView(RegistryModel):
    """One current or historical interval, with no transport state."""

    uid: RegistryUid
    runtime_uid: RegistryUid
    machine_uid: RegistryUid
    started_at: datetime
    ended_at: datetime | None
    close_reason: AssociationCloseReason | None


class MachineAssociationView(RegistryModel):
    """The Machine timeline with the associated Runtime represented as metadata."""

    association: AssociationView
    runtime: RuntimeView
