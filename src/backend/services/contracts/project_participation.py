"""Define current participation reads and Backend-owned role administration."""

from typing import Protocol
from uuid import UUID

from src.backend.domain.project import ProjectState
from src.backend.domain.project_role import ProjectRole
from src.backend.domain.registry import AgentRuntime
from src.backend.domain.role_assignment import RoleAssignment


class ProjectParticipationRepository(Protocol):
    """Worker-local PostgreSQL capabilities for role Services and Node authority.

    ProjectParticipationService writes through this port; Node communication
    Services consume reads only. Reads return None for genuine absence and raise
    PersistenceError for unavailable storage. Backend writes share the injected
    TransactionManager and audit Session; no method commits or performs host I/O.
    MVP-04B supplies the SQLAlchemy implementation and Alembic mapping.

    Open assignments are unique by role and globally by Runtime, enforced
    atomically in PostgreSQL. Historical references cannot be erased or rewritten.
    Node's database principal gains no administrative write/locking privilege.
    """

    def get_project_state(self, project_uid: UUID, *, for_update: bool = False) -> ProjectState | None:
        """Read existence/activity using only projects.uid/state, including INACTIVE.

        None means no matching Project. Do not reconstruct its repository/account
        association or broaden Node column grants; failures raise PersistenceError.
        Backend lifecycle/assignment writers use for_update to serialize admission
        with Project deactivation. Node readers always leave it false.
        """
        ...

    def get_runtime(self, runtime_uid: UUID, *, for_update: bool = False) -> AgentRuntime | None:
        """Read current Runtime lifecycle, without assuming a live Session."""
        ...

    def get_role(self, role_uid: UUID, *, for_update: bool = False) -> ProjectRole | None:
        """Read one role definition, including its current exact permission set."""
        ...

    def list_roles(self, project_uid: UUID) -> tuple[ProjectRole, ...]:
        """Return this Project's roles; empty means no definitions, never failure."""
        ...

    def get_role_assignment(self, role_uid: UUID) -> RoleAssignment | None:
        """Read the current occupant only; disconnect/suspension retain occupancy."""
        ...

    def get_runtime_assignment(self, runtime_uid: UUID) -> RoleAssignment | None:
        """Read this Runtime's single open assignment across the installation."""
        ...

    def add_role(self, role: ProjectRole) -> None:
        """Stage one new definition, rejecting identity collisions without overwrite."""
        ...

    def add_assignment(self, assignment: RoleAssignment) -> None:
        """Stage occupancy, raising RegistryConflictError for either occupied side.

        A concurrent conflict must roll back the outer administrative transaction,
        including its audit. This method cannot release another assignment.
        """
        ...

    def get_assignment(self, assignment_uid: UUID, *, for_update: bool = False) -> RoleAssignment | None:
        """Read retained open/closed occupancy by UID, optionally lock for release."""
        ...

    def save_assignment(self, assignment: RoleAssignment) -> None:
        """Stage closure only on the caller-locked association, never erase history.

        Preserve UID/role/Runtime/assigned time. An established release time cannot
        change. RegistryConflictError means changed association; missing raises
        CommunicationNotFoundError. Flush before a replacement insert so the open
        uniqueness constraint is released within the same atomic audit scope.
        """
        ...
