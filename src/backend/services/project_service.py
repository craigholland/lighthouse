"""Coordinate Project CRUD through service models, domain values and an injected port."""

from dataclasses import replace
from datetime import UTC, datetime
from typing import overload
from uuid import UUID, uuid4

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.project import ProjectNotFoundError
from src.backend.domain.administration import AdministrativeAudit, OwnerAuthority
from src.backend.domain.errors.registry import RegistryConflictError
from src.backend.domain.project import Project, ProjectState
from src.backend.services.contracts.administrative_audit import AdministrativeAuditRepository
from src.backend.services.models.project import ProjectCreate, ProjectModel, ProjectUpdate
from src.backend.services.contracts.project_repository import ProjectRepository
from src.backend.services.contracts.transaction import TransactionManager


class ProjectService:
    """Own creation, reads, descriptive replacement and retained Project lifecycle.

    The repository stores native Project objects; public results are Pydantic
    ProjectModel values. The service generates local UUIDs and translates between
    those representations without selecting infrastructure or verifying GitHub.
    Each operation owns a short transaction. Explicitly shared nested scopes join
    a larger application transaction without independently committing it.
    """

    def __init__(self, repository: ProjectRepository, transactions: TransactionManager,
                 audit: AdministrativeAuditRepository | None = None) -> None:
        """Retain the consuming storage capability without opening resources.

        Args:
            repository: Caller-owned implementation with its own lifecycle/failures.
            transactions: Explicit boundary sharing the repository's persistence scope.
            audit: Shared audit port required by explicit lifecycle operations.
        """
        self._repository = repository
        self._transactions = transactions
        self._audit = audit

    @overload
    def create(self, project: ProjectCreate) -> ProjectModel:
        """Create from the canonical validated input representation and return service output."""
        ...

    @overload
    def create(
        self, *, repo_account_uid: UUID, github_repository_id: int,
        github_repository: str, name: str, description: str
    ) -> ProjectModel:
        """Build the canonical input from complete keyword fields, then delegate creation."""
        ...

    def create(
        self, project: ProjectCreate | None = None, **fields: object
    ) -> ProjectModel:
        """Create one native Project and return its validated output representation.

        Args:
            project: Canonical ProjectCreate input, exclusive of individual fields.
            **fields: Complete creation fields used to construct ProjectCreate.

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
            raise TypeError(error_messages.PROVIDE_EITHER_PROJECTCREATE_OR_INDIVIDUAL_FIELDS)
        if not isinstance(project, ProjectCreate):
            raise TypeError(error_messages.PROJECT_MUST_BE_A_PROJECTCREATE)

        domain_project = Project(
            uid=uuid4(),
            repo_account_uid=project.repo_account_uid,
            github_repository_id=project.github_repository_id,
            name=project.name,
            description=project.description,
            github_repository=project.github_repository,
        )
        with self._transactions.transaction():
            self._repository.add(domain_project)
            return ProjectModel.model_validate(domain_project)

    def get(self, project_uid: UUID) -> ProjectModel | None:
        """Translate a stored domain Project to output, or return None when absent.

        Failed repository reads or invalid stored fields propagate as errors, never
        as a missing Project.
        """
        with self._transactions.transaction(read_only=True):
            project = self._repository.get(project_uid)
            return None if project is None else ProjectModel.model_validate(project)

    def list(self, *, state: ProjectState | None = None) -> tuple[ProjectModel, ...]:
        """Read all Projects by default, or one explicitly selected lifecycle state.

        An empty tuple is a successful empty read. Repository and model-validation
        errors propagate. None preserves all-state discovery and uncertain-Save
        reconciliation; the native workspace explicitly requests ACTIVE. UID reads
        remain independent of filtering. This small MVP filter adds no repository
        query language, pagination or transaction ownership.
        """
        if state is not None and not isinstance(state, ProjectState):
            raise TypeError(error_messages.STATE_MUST_BE_A_PROJECTSTATE_OR_NONE)
        with self._transactions.transaction(read_only=True):
            return tuple(ProjectModel.model_validate(project) for project in self._repository.list()
                         if state is None or project.state is state)

    def update(self, project_uid: UUID, project: ProjectUpdate) -> ProjectModel:
        """Replace name/description while preserving identity and repository association.

        Args:
            project_uid: Existing Project identity.
            project: Complete descriptive replacement, not creation or a partial patch.

        Returns:
            The updated ProjectModel; the original immutable domain value is untouched.

        Raises:
            ProjectNotFoundError: The read or subsequent save found no Project.
            TypeError: Input is not the focused ProjectUpdate representation.

        Read and save share the application's transaction; storage failures roll back.
        """
        if type(project) is not ProjectUpdate:
            raise TypeError(error_messages.PROJECT_MUST_BE_A_PROJECTUPDATE)
        with self._transactions.transaction():
            existing = self._repository.get(project_uid)
            if existing is None:
                raise ProjectNotFoundError(project_uid)
            updated = replace(existing, name=project.name, description=project.description)
            self._repository.save(updated)
            return ProjectModel.model_validate(updated)

    def delete(self, project_uid: UUID, *, owner: OwnerAuthority) -> None:
        """Soft-deactivate once; retain identity, association, occupancy and history."""
        self._change_state(project_uid, ProjectState.INACTIVE, owner)

    def reactivate(self, project_uid: UUID, *, owner: OwnerAuthority) -> ProjectModel:
        """Idempotently restore the same Project; pending work rechecks eligibility."""
        return self._change_state(project_uid, ProjectState.ACTIVE, owner)

    def _change_state(self, project_uid: UUID, state: ProjectState, owner: OwnerAuthority) -> ProjectModel:
        """Commit one locked state change and its audit without external I/O.

        Missing records raise ProjectNotFoundError, including repeated requests
        for a missing identity. A repeated desired state writes no duplicate audit.
        Legacy CRUD composition remains usable, but cannot mutate lifecycle until
        its shared audit dependency is supplied by the native lifecycle boundary.
        """
        if self._audit is None:
            raise RegistryConflictError(error_messages.PROJECT_LIFECYCLE_AUDIT_IS_NOT_CONFIGURED)
        with self._transactions.transaction():
            project = self._repository.get(project_uid, for_update=True)
            if project is None:
                raise ProjectNotFoundError(project_uid)
            updated = project.deactivate() if state is ProjectState.INACTIVE else project.reactivate()
            if updated != project:
                self._repository.save_state(updated)
                self._audit.append(AdministrativeAudit(uuid4(), "project.deactivate" if state is ProjectState.INACTIVE
                                                      else "project.reactivate", owner.actor, project_uid,
                                                      datetime.now(UTC)))
            return ProjectModel.model_validate(updated)
