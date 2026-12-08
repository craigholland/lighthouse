"""Validate minimum Owner role administration without Runtime lifecycle changes."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.backend.domain.permissions.message import Message as MessagePermission
from src.backend.domain.project_role import ProjectRole
from src.backend.domain.role_assignment import RoleAssignment


class ProjectRoleCreate(BaseModel):
    """Create one configurable role with explicitly selected messaging grants."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    project_uid: UUID
    name: str = Field(strict=True, min_length=1)
    description: str = Field(default="", strict=True)
    responsibilities: tuple[str, ...] = ()
    permissions: frozenset[MessagePermission] = frozenset()


class RoleAssignmentCreate(BaseModel):
    """Request occupancy by a persistent Runtime; a Session is not required."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    project_role_uid: UUID
    runtime_uid: UUID


class RoleAssignmentReplace(BaseModel):
    """Replace only the expected open association; a stale Owner view conflicts."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    project_role_uid: UUID
    runtime_uid: UUID
    expected_assignment_uid: UUID


class ProjectParticipationView(BaseModel):
    """Owner administrative snapshot; never an ordinary Runtime-facing address book."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    project_uid: UUID
    roles: tuple[ProjectRole, ...]
    assignments: tuple[RoleAssignment, ...]
