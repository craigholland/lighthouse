"""Project CRUD against an injected storage contract."""

from dataclasses import replace
from typing import overload
from uuid import UUID, uuid4

from src.backend.domain.errors.project import ProjectNotFoundError
from src.backend.domain.project import Project
from src.backend.services.models.project import ProjectCreate, ProjectModel
from src.backend.services.contracts.project_repository import ProjectRepository


class ProjectService:
    def __init__(self, repository: ProjectRepository) -> None:
        self._repository = repository

    @overload
    def create(self, project: ProjectCreate) -> ProjectModel: ...

    @overload
    def create(
        self, *, name: str, description: str, github_repository: str
    ) -> ProjectModel: ...

    def create(
        self, project: ProjectCreate | None = None, **fields: str
    ) -> ProjectModel:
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
        project = self._repository.get(project_id)
        return None if project is None else ProjectModel.model_validate(project)

    def list(self) -> tuple[ProjectModel, ...]:
        return tuple(ProjectModel.model_validate(project) for project in self._repository.list())

    def update(self, project_id: UUID, project: ProjectCreate) -> ProjectModel:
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
        if not self._repository.delete(project_id):
            raise ProjectNotFoundError(project_id)
