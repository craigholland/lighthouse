"""Storage capabilities required by ProjectService, expressed in domain types."""

from typing import Protocol
from uuid import UUID

from src.backend.domain.project import Project


class ProjectRepository(Protocol):
    def add(self, project: Project) -> None: ...

    def get(self, project_id: UUID) -> Project | None: ...

    def list(self) -> tuple[Project, ...]: ...

    def save(self, project: Project) -> None: ...

    def delete(self, project_id: UUID) -> bool: ...
