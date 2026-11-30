"""Own project-scoped role definitions and declared communication permissions."""

from dataclasses import dataclass
from uuid import UUID

from src.backend.domain.permissions import Permission


@dataclass(frozen=True, slots=True)
class ProjectRole:
    """A role definition belonging to one project, independent of an agent.

    Attributes:
        id: Local role-definition identity.
        project_id: Local identity of the associated project.
        name: Role name supplied by the caller.
        description: Description of the role's purpose.
        responsibilities: Immutable declared duties, empty by default.
        permissions: Immutable declared permission members, empty by default.

    This frozen/slotted record neither assigns agents nor enforces permissions
    or validates that the referenced project exists.
    """

    id: UUID
    project_id: UUID
    name: str
    description: str
    responsibilities: tuple[str, ...] = ()
    permissions: frozenset[Permission] = frozenset()
