"""Translate the Project contract through PostgreSQL without owning commits."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.project import Project, ProjectState
from src.backend.domain.errors.project import DuplicateRepositoryError, ProjectAssociationError, ProjectNotFoundError, ProjectRepoAccountNotFoundError
from src.backend.infrastructure.database.models.project_record import ProjectRecord
from src.backend.infrastructure.database.repositories._operations import operation


class ProjectRepository:
    """Own Project mapping/constraints within an explicitly injected transaction."""

    def __init__(self, session: Session):
        """Retain the caller's worker-owned Session without connecting or provisioning."""
        self._session = session

    def add(self, project: Project) -> None:
        """Flush one new domain association; the application scope owns commit.

        Raises:
            DuplicateRepositoryError: Numeric repository identity is already present.
            ProjectRepoAccountNotFoundError: Owning account is absent.
            ValueError: Local UUID collides or numeric identity violates its contract.
            PersistenceError: Other database failure; never infer a business conflict.
        """
        _require_repository_id(project.github_repository_id)
        with operation(self._session):
            self._session.add(ProjectRecord(uid=project.uid, repo_account_uid=project.repo_account_uid,
                github_repository_id=project.github_repository_id, github_repository=project.github_repository,
                name=project.name, description=project.description, state=project.state.value))
            try:
                self._session.flush()
            except IntegrityError as error:
                constraint = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
                if constraint == "uq_projects_github_repository_id":
                    raise DuplicateRepositoryError(project.github_repository_id) from None
                if constraint == "fk_projects_repo_account_uid_repo_accounts":
                    raise ProjectRepoAccountNotFoundError(project.repo_account_uid) from None
                if constraint == "pk_projects":
                    raise ValueError(error_messages.PROJECT_LOCAL_IDENTITY_ALREADY_EXISTS) from None
                raise

    def get(self, project_uid: UUID, *, for_update: bool = False) -> Project | None:
        """Read a detached native value or None; storage failures are not absence."""
        with operation(self._session):
            query = select(ProjectRecord).where(ProjectRecord.uid == project_uid)
            if for_update:
                query = query.with_for_update().execution_options(populate_existing=True)
            row = self._session.scalar(query)
            return None if row is None else _native(row)

    def list(self) -> tuple[Project, ...]:
        """Translate all Projects without imposing ordering or leaking ORM records."""
        with operation(self._session):
            return tuple(_native(row) for row in self._session.scalars(select(ProjectRecord)))

    def save(self, project: Project) -> None:
        """Lock the identity and change descriptive fields only, never upsert.

        A missing identity raises ProjectNotFoundError. Any changed permanent
        association raises ProjectAssociationError before modifying descriptions.
        Concurrent complete descriptive replacements serialize with last-writer wins.
        """
        _require_repository_id(project.github_repository_id)
        with operation(self._session):
            row = self._session.scalar(select(ProjectRecord).where(ProjectRecord.uid == project.uid)
                .with_for_update().execution_options(populate_existing=True))
            if row is None:
                raise ProjectNotFoundError(project.uid)
            if (row.repo_account_uid, row.github_repository_id, row.github_repository) != (project.repo_account_uid, project.github_repository_id, project.github_repository):
                raise ProjectAssociationError(project.uid)
            row.name, row.description = project.name, project.description
            self._session.flush()

    def save_state(self, project: Project) -> None:
        """Change only lifecycle state on a retained, locked Project identity."""
        with operation(self._session):
            row = self._session.scalar(select(ProjectRecord).where(ProjectRecord.uid == project.uid)
                .with_for_update().execution_options(populate_existing=True))
            if row is None:
                raise ProjectNotFoundError(project.uid)
            if (row.repo_account_uid, row.github_repository_id, row.github_repository, row.name, row.description) != (project.repo_account_uid, project.github_repository_id, project.github_repository, project.name, project.description):
                raise ProjectAssociationError(project.uid)
            row.state = project.state.value
            self._session.flush()


def _require_repository_id(repository_id: int) -> None:
    """Preserve the strict positive signed-64-bit input rule before driver coercion."""
    if type(repository_id) is not int or not 0 < repository_id <= 2**63 - 1:
        raise ValueError(error_messages.GITHUB_REPOSITORY_ID_MUST_BE_A_POSITIVE_SIGNED_64_BIT_INTEGER)


def _native(row: ProjectRecord) -> Project:
    """Copy scalar values while the Session is active into an immutable domain value."""
    return Project(uid=row.uid, repo_account_uid=row.repo_account_uid,
        github_repository_id=row.github_repository_id, github_repository=row.github_repository,
        name=row.name, description=row.description, state=ProjectState(row.state))
