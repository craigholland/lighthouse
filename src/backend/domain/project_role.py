"""A project's role definition and declared permissions."""

from dataclasses import dataclass
from uuid import UUID

from src.backend.domain.permissions import Permission


@dataclass(frozen=True, slots=True)
class ProjectRole:
    id: UUID
    project_id: UUID
    name: str
    description: str
    responsibilities: tuple[str, ...] = ()
    permissions: frozenset[Permission] = frozenset()
