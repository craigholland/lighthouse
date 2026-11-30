"""Implement ProjectRepository using Project-specific SQL and native row mapping."""

import sqlite3
from uuid import UUID

from src.backend.domain.project import Project
from src.backend.domain.errors.project import (
    DuplicateRepositoryError, ProjectAssociationError, ProjectNotFoundError,
    ProjectRepoAccountNotFoundError,
)
from src.backend.infrastructure.adapters.sqlite.sqlite_adapter import SQLiteAdapter
from src.backend.infrastructure.database.project_schema import PROJECT_SCHEMA, require_current_schema


class ProjectDB:
    """SQLite implementation of the application-owned Project storage capability.

    The injected adapter owns connection/transaction mechanics; this class owns
    the projects schema, parameterized operations and domain reconstruction.
    Each call owns one transaction, not a multi-call service unit of work. The
    caller retains adapter lifetime and same-thread ownership.
    """

    def __init__(self, adapter: SQLiteAdapter, *, initialize_schema: bool = True) -> None:
        """Retain the adapter and optionally provision the projects table immediately.

        Args:
            adapter: Already-open caller-owned SQLite connection capability.
            initialize_schema: Run repeatable CREATE TABLE when true; metadata queries
                must pass False to avoid any initialization.

        Schema/storage failures propagate. Construction does not seed or migrate data.
        """
        self._adapter = adapter
        if initialize_schema:
            with adapter.transaction() as connection:
                connection.execute("SELECT uid FROM repo_accounts LIMIT 0")
                connection.execute(PROJECT_SCHEMA.replace("CREATE TABLE", "CREATE TABLE IF NOT EXISTS", 1))
                require_current_schema(connection)

    def add(self, project: Project) -> None:
        """Insert one permanent association using canonical UUIDs and exact integers.

        Raises:
            DuplicateRepositoryError: SQLite rejected an existing numeric repository ID.
            ProjectRepoAccountNotFoundError: The required owner UUID is absent.
            ValueError: The local UUID exists or numeric ID is outside the input contract.

        INSERT acquires the writer before schema reads, avoiding a deferred read-to-
        write lock upgrade between competing registrations. The same transaction
        verifies schema before commit, including rejected inserts; unsupported schema
        or triggers roll back every write. Other SQLite failures propagate.
        """
        _require_repository_id(project.github_repository_id)
        with self._adapter.transaction() as connection:
            try:
                result = connection.execute(
                    """INSERT INTO projects
                    (uid, repo_account_uid, github_repository_id, github_repository, name, description)
                    VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(github_repository_id) DO NOTHING""",
                    (str(project.uid), str(project.repo_account_uid), project.github_repository_id,
                     project.github_repository, project.name, project.description),
                )
            except sqlite3.IntegrityError as error:
                require_current_schema(connection)
                if error.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_FOREIGNKEY:
                    raise ProjectRepoAccountNotFoundError(project.repo_account_uid) from None
                if error.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_PRIMARYKEY:
                    raise ValueError("Project local identity already exists") from None
                raise
            require_current_schema(connection)
            if result.rowcount == 0:
                raise DuplicateRepositoryError(project.github_repository_id)

    def get(self, project_uid: UUID) -> Project | None:
        """Read one UUID and reconstruct a native Project, or return None for absence.

        Malformed stored UUIDs raise sqlite3.DataError. Other invalid descriptive data
        is left for service-output validation; no error is converted to absence.
        """
        with self._adapter.transaction() as connection:
            require_current_schema(connection)
            row = connection.execute(
                "SELECT uid, repo_account_uid, github_repository_id, github_repository, name, description FROM projects WHERE uid = ?",
                (str(project_uid),),
            ).fetchone()
        return None if row is None else _to_project(row)

    def list(self) -> tuple[Project, ...]:
        """Return all reconstructed native Projects, with no SQL ordering guarantee.

        An empty tuple is a successful empty table read. Row-mapping and SQLite
        failures propagate rather than returning partial or fabricated results.
        """
        with self._adapter.transaction() as connection:
            require_current_schema(connection)
            rows = connection.execute(
                "SELECT uid, repo_account_uid, github_repository_id, github_repository, name, description FROM projects"
            ).fetchall()
        return tuple(_to_project(row) for row in rows)

    def save(self, project: Project) -> None:
        """Atomically replace only name/description when every association field matches.

        Raises:
            ProjectNotFoundError: The local UUID is absent; save never inserts a row.
            ProjectAssociationError: Owner, numeric repository ID or full name differs.
            ValueError: The numeric identity is not a strict positive signed-64-bit int.

        Identity is preserved and other SQLite failures propagate with rollback.
        This operation does not atomically include an earlier service read.
        """
        _require_repository_id(project.github_repository_id)
        with self._adapter.transaction() as connection:
            require_current_schema(connection)
            result = connection.execute(
                """UPDATE projects SET name = ?, description = ?
                WHERE uid = ? AND repo_account_uid = ? AND github_repository_id = ? AND github_repository = ?""",
                (project.name, project.description, str(project.uid), str(project.repo_account_uid),
                 project.github_repository_id, project.github_repository),
            )
            if result.rowcount == 0:
                if connection.execute("SELECT 1 FROM projects WHERE uid = ?", (str(project.uid),)).fetchone() is None:
                    raise ProjectNotFoundError(project.uid)
                raise ProjectAssociationError(project.uid)

    def delete(self, project_uid: UUID) -> bool:
        """Delete by UUID in one transaction and report whether a row was removed.

        Returns:
            True when the row existed, otherwise False. No cascading cleanup occurs.
        """
        with self._adapter.transaction() as connection:
            require_current_schema(connection)
            result = connection.execute("DELETE FROM projects WHERE uid = ?", (str(project_uid),))
            return result.rowcount > 0


def _require_repository_id(repository_id: int) -> None:
    """Reject non-integer/coerced native IDs before SQLite affinity can equate them.

    Raises:
        ValueError: The identity is Boolean, non-integer or outside signed-64-bit range.
    """
    if type(repository_id) is not int or not 0 < repository_id <= 2**63 - 1:
        raise ValueError("GitHub repository ID must be a positive signed-64-bit integer")


def _to_project(row: tuple) -> Project:
    """Translate a persisted row without adding domain validation rules.

    Raises:
        sqlite3.DataError: A stored local/owner UUID cannot be parsed by UUID.

    Descriptive values are passed to the native dataclass unchanged; service
    representations perform their own subsequent validation.
    """
    try:
        project_uid = UUID(row[0])
        repo_account_uid = UUID(row[1])
        if str(project_uid) != row[0] or str(repo_account_uid) != row[1]:
            raise ValueError("Stored UUID text is not canonical")
    except (ValueError, TypeError, AttributeError) as error:
        raise sqlite3.DataError("Stored Project UUID is invalid") from error
    return Project(
        uid=project_uid, repo_account_uid=repo_account_uid, github_repository_id=row[2],
        github_repository=row[3], name=row[4], description=row[5],
    )
