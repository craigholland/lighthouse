"""Implement ProjectRepository using Project-specific SQL and native row mapping."""

import sqlite3
from uuid import UUID

from src.backend.domain.project import Project
from src.backend.infrastructure.adapters.sqlite.sqlite_adapter import SQLiteAdapter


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
                connection.execute(
                    """CREATE TABLE IF NOT EXISTS projects (
                        id TEXT PRIMARY KEY,
                        name TEXT NOT NULL,
                        description TEXT NOT NULL,
                        github_repository TEXT NOT NULL
                    )"""
                )

    def add(self, project: Project) -> None:
        """Insert a native Project using canonical UUID text and bound descriptive fields.

        Raises:
            sqlite3.IntegrityError: The local UUID already exists.

        The transaction does not replace an existing row; other SQLite failures
        propagate and roll back the operation.
        """
        with self._adapter.transaction() as connection:
            connection.execute(
                "INSERT INTO projects (id, name, description, github_repository) VALUES (?, ?, ?, ?)",
                (str(project.id), project.name, project.description, project.github_repository),
            )

    def get(self, project_id: UUID) -> Project | None:
        """Read one UUID and reconstruct a native Project, or return None for absence.

        Malformed stored UUIDs raise sqlite3.DataError. Other invalid descriptive data
        is left for service-output validation; no error is converted to absence.
        """
        with self._adapter.transaction() as connection:
            row = connection.execute(
                "SELECT id, name, description, github_repository FROM projects WHERE id = ?",
                (str(project_id),),
            ).fetchone()
        return None if row is None else _to_project(row)

    def list(self) -> tuple[Project, ...]:
        """Return all reconstructed native Projects, with no SQL ordering guarantee.

        An empty tuple is a successful empty table read. Row-mapping and SQLite
        failures propagate rather than returning partial or fabricated results.
        """
        with self._adapter.transaction() as connection:
            rows = connection.execute(
                "SELECT id, name, description, github_repository FROM projects"
            ).fetchall()
        return tuple(_to_project(row) for row in rows)

    def save(self, project: Project) -> None:
        """Replace descriptive columns for an existing UUID in one transaction.

        Raises:
            LookupError: No matching row was updated; save does not insert a new row.

        Identity is preserved and other SQLite failures propagate with rollback.
        This operation does not atomically include an earlier service read.
        """
        with self._adapter.transaction() as connection:
            result = connection.execute(
                "UPDATE projects SET name = ?, description = ?, github_repository = ? WHERE id = ?",
                (project.name, project.description, project.github_repository, str(project.id)),
            )
            if result.rowcount == 0:
                raise LookupError(f"Project {project.id} does not exist")

    def delete(self, project_id: UUID) -> bool:
        """Delete by UUID in one transaction and report whether a row was removed.

        Returns:
            True when the row existed, otherwise False. No cascading cleanup occurs.
        """
        with self._adapter.transaction() as connection:
            result = connection.execute("DELETE FROM projects WHERE id = ?", (str(project_id),))
            return result.rowcount > 0


def _to_project(row: tuple[str, str, str, str]) -> Project:
    """Translate a persisted row without adding domain validation rules.

    Raises:
        sqlite3.DataError: The stored UUID cannot be parsed by UUID.

    Descriptive values are passed to the native dataclass unchanged; service
    representations perform their own subsequent validation.
    """
    try:
        project_id = UUID(row[0])
    except (ValueError, TypeError, AttributeError) as error:
        raise sqlite3.DataError("Stored Project UUID is invalid") from error
    return Project(
        id=project_id, name=row[1], description=row[2], github_repository=row[3]
    )
