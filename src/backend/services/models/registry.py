"""Expose bounded Registry representations without leaking persistence types."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.backend.domain.registry_lifecycle import AssociationCloseReason, RegistryStatus, RuntimeStatus


class RegistryModel(BaseModel):
    """Frozen service representation with no undeclared caller fields."""

    model_config = ConfigDict(extra="forbid", frozen=True, from_attributes=True)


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


class AssociateMachine(RegistryModel):
    """Bind the exact destination and optional old interval to the request."""

    machine_uid: UUID
    expected_uid: UUID | None = None

    @field_validator("machine_uid", "expected_uid", mode="before")
    @classmethod
    def exact_ids(cls, value):
        """Reject UUID aliases; a missing source means create only."""
        return None if value is None else canonical_uid(value)


class CloseAssociation(RegistryModel):
    """Close a known open interval without selecting another Machine."""

    expected_uid: UUID

    @field_validator("expected_uid", mode="before")
    @classmethod
    def exact_id(cls, value):
        """Reject UUID aliases and missing identity."""
        return canonical_uid(value)


class AgentView(RegisterIdentity):
    """Safe Agent metadata and lifecycle."""

    uid: UUID
    status: RegistryStatus


class RuntimeView(RegisterIdentity):
    """Safe Runtime metadata, immutable parent and lifecycle."""

    uid: UUID
    agent_uid: UUID
    status: RuntimeStatus


class MachineView(RegisterMachine):
    """Safe Machine metadata and lifecycle, not certificate or trust status."""

    uid: UUID
    status: RegistryStatus
    registered_at: datetime
    retired_at: datetime | None


class AssociationView(RegistryModel):
    """One current or historical interval, with no transport state."""

    uid: UUID
    runtime_uid: UUID
    machine_uid: UUID
    started_at: datetime
    ended_at: datetime | None
    close_reason: AssociationCloseReason | None



class MachineAssociationView(RegistryModel):
    """The Machine timeline with the associated Runtime represented as metadata."""

    association: AssociationView
    runtime: RuntimeView
