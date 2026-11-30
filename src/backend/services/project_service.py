"""Coordinate Project CRUD through service models, domain values and an injected port."""

from dataclasses import replace
from typing import overload
from uuid import UUID, uuid4

from src.backend.domain.errors.project import ProjectNotFoundError
from src.backend.domain.project import Project
from src.backend.services.models.project import ProjectCreate, ProjectModel
from src.backend.services.contracts.project_repository import ProjectRepository


class ProjectService:
    """Own validated Project creation, reads, full replacement and deletion.

    The repository stores native Project objects; public results are Pydantic
    ProjectModel values. The service generates local UUIDs and translates between
    those representations without selecting infrastructure or verifying GitHub.
    Repository operations are separate calls, not one service-wide transaction.
    """

    def __init__(self, repository: ProjectRepository) -> None:
        """Retain the consuming storage capability without opening resources.

        Args:
            repository: Caller-owned implementation with its own lifecycle/failures.
        """
        self._repository = repository

    @overload
    def create(self, project: ProjectCreate) -> ProjectModel:
        """Create from the canonical validated input representation and return service output."""
        ...

    @overload
    def create(
        self, *, name: str, description: str, github_repository: str
    ) -> ProjectModel:
        """Build the canonical input from complete keyword fields, then delegate creation."""
        ...

    def create(
        self, project: ProjectCreate | None = None, **fields: str
    ) -> ProjectModel:
        """Create one native Project and return its validated output representation.

        Args:
            project: Canonical ProjectCreate input, exclusive of individual fields.
            **fields: Complete descriptive fields used to construct ProjectCreate.

        Returns:
            ProjectModel with one newly generated local UUID.

        Raises:
            TypeError: An input object is invalid or mixed with individual fields.
            ValidationError: Individual fields fail ProjectCreate validation.

        Field-based calls delegate to this same model path. The repository receives
        one domain object; storage failures propagate without a retry/fallback.
        """
        if project is None:
            return self.create(ProjectCreate(**fields))
        if fields:
            raise TypeError("provide either ProjectCreate or individual fields")
        if not isinstance(project, ProjectCreate):
            raise TypeError("project must be a ProjectCreate")

        domain_project = Project(
            id=uuid4(),
            name=project.name,
            description=project.description,
            github_repository=project.github_repository,
        )
        self._repository.add(domain_project)
        return ProjectModel.model_validate(domain_project)

    def get(self, project_id: UUID) -> ProjectModel | None:
        """Translate a stored domain Project to output, or return None when absent.

        Failed repository reads or invalid stored fields propagate as errors, never
        as a missing Project.
        """
        project = self._repository.get(project_id)
        return None if project is None else ProjectModel.model_validate(project)

    def list(self) -> tuple[ProjectModel, ...]:
        """Translate all stored Projects to an output tuple without imposing ordering.

        An empty tuple is a successful empty read. Repository and model-validation
        errors propagate; filtering and pagination are not implemented.
        """
        return tuple(ProjectModel.model_validate(project) for project in self._repository.list())

    def update(self, project_id: UUID, project: ProjectCreate) -> ProjectModel:
        """Replace all descriptive fields while preserving the original local UUID.

        Args:
            project_id: Existing Project identity.
            project: Complete validated replacement, not a partial patch.

        Returns:
            The updated ProjectModel; the original immutable domain value is untouched.

        Raises:
            ProjectNotFoundError: The initial repository read found no Project.

        Read and save are separate operations; later storage failures propagate.
        """
        existing = self._repository.get(project_id)
        if existing is None:
            raise ProjectNotFoundError(project_id)
        updated = replace(
            existing,
            name=project.name,
            description=project.description,
            github_repository=project.github_repository,
        )
        self._repository.save(updated)
        return ProjectModel.model_validate(updated)

    def delete(self, project_id: UUID) -> None:
        """Delete a Project and return None on success, without relationship cleanup.

        Raises:
            ProjectNotFoundError: The repository reports that no Project was deleted.

        Other storage failures propagate rather than becoming missing-record errors.
        """
        if not self._repository.delete(project_id):
            raise ProjectNotFoundError(project_id)
