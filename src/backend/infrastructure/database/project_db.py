"""Project-specific SQLite storage implementing ProjectRepository."""

import sqlite3
from uuid import UUID

from src.backend.domain.project import Project
from src.backend.infrastructure.adapters.sqlite.sqlite_adapter import SQLiteAdapter


class ProjectDB:
    def __init__(self, adapter: SQLiteAdapter, *, initialize_schema: bool = True) -> None:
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
        with self._adapter.transaction() as connection:
            connection.execute(
                "INSERT INTO projects (id, name, description, github_repository) VALUES (?, ?, ?, ?)",
                (str(project.id), project.name, project.description, project.github_repository),
            )

    def get(self, project_id: UUID) -> Project | None:
        with self._adapter.transaction() as connection:
            row = connection.execute(
                "SELECT id, name, description, github_repository FROM projects WHERE id = ?",
                (str(project_id),),
            ).fetchone()
        return None if row is None else _to_project(row)

    def list(self) -> tuple[Project, ...]:
        with self._adapter.transaction() as connection:
            rows = connection.execute(
                "SELECT id, name, description, github_repository FROM projects"
            ).fetchall()
        return tuple(_to_project(row) for row in rows)

    def save(self, project: Project) -> None:
        with self._adapter.transaction() as connection:
            result = connection.execute(
                "UPDATE projects SET name = ?, description = ?, github_repository = ? WHERE id = ?",
                (project.name, project.description, project.github_repository, str(project.id)),
            )
            if result.rowcount == 0:
                raise LookupError(f"Project {project.id} does not exist")

    def delete(self, project_id: UUID) -> bool:
        with self._adapter.transaction() as connection:
            result = connection.execute("DELETE FROM projects WHERE id = ?", (str(project_id),))
            return result.rowcount > 0


def _to_project(row: tuple[str, str, str, str]) -> Project:
    try:
        project_id = UUID(row[0])
    except (ValueError, TypeError, AttributeError) as error:
        raise sqlite3.DataError("Stored Project UUID is invalid") from error
    return Project(
        id=project_id, name=row[1], description=row[2], github_repository=row[3]
    )
