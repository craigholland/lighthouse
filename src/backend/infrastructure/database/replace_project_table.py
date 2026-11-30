"""Provide the explicit, backup-first replacement of preliminary Projects only.

Run deliberately with the application stopped after reviewed code is merged.
This command never reads credentials, provisions relationship tables, changes
journal mode or handles arbitrary schemas. Imports and repository/API startup
do not invoke it. A current table is verified and retained, including its rows.
"""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from src.backend.infrastructure.adapters.sqlite.sqlite_adapter import SQLiteAdapter
from src.backend.infrastructure.database.github_authorization_db import GithubAuthorizationDB
from src.backend.infrastructure.database.project_schema import (
    PROJECT_SCHEMA, normalized_schema, project_schema_state, require_current_schema,
)
from src.backend.infrastructure.database.repo_account_db import RepoAccountDB


def _related_snapshot(connection: sqlite3.Connection) -> tuple:
    """Verify known relationship schemas and snapshot all non-Project state.

    Expected DDL is obtained from its existing owners in isolated memory. Stored
    account/binding rows are non-secret metadata and copied without credential
    access. Unknown schemas fail before any Project replacement.

    Raises:
        sqlite3.DatabaseError: A prerequisite table is missing or incompatible.
    """
    with closing(SQLiteAdapter(":memory:")) as expected:
        RepoAccountDB(expected)
        GithubAuthorizationDB(expected)
        with expected.transaction() as reference:
            for name in ("repo_accounts", "repo_account_authorizations"):
                wanted = reference.execute("SELECT sql FROM sqlite_master WHERE name = ?", (name,)).fetchone()
                actual = connection.execute("SELECT type, sql FROM sqlite_master WHERE name = ?", (name,)).fetchone()
                if actual is None or actual[0] != "table" or normalized_schema(actual[1]) != normalized_schema(wanted[0]):
                    raise sqlite3.DatabaseError("Repo Account or authorization schema is incompatible")
    return (
        connection.execute("SELECT * FROM repo_accounts ORDER BY id").fetchall(),
        connection.execute("SELECT * FROM repo_account_authorizations ORDER BY account_id").fetchall(),
        connection.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE tbl_name != 'projects' COLLATE NOCASE ORDER BY type,name").fetchall(),
    )


def _check_integrity(connection: sqlite3.Connection) -> None:
    """Require SQLite integrity and foreign-key consistency without repairing either.

    Raises:
        sqlite3.DatabaseError: Any integrity or foreign-key violation is reported.
    """
    if connection.execute("PRAGMA integrity_check").fetchall() != [("ok",)] or connection.execute("PRAGMA foreign_key_check").fetchall():
        raise sqlite3.DatabaseError("Database integrity or foreign-key check failed")


def replace_project_table(database: Path, backup: Path) -> dict:
    """Back up a stopped, existing database and replace only its known obsolete table.

    Args:
        database: Explicit existing application database; missing files are rejected.
        backup: New file in an existing directory outside this source checkout.

    Returns:
        Non-secret receipt with paths, original Project count and replaced/current
        outcome. A current table retains every row, with no destructive DDL.

    Raises:
        ValueError: Paths are invalid or backup is inside the source checkout.
        OSError: Exclusive backup-file creation fails; existing files are not reused.
        sqlite3.Error: Schemas, backup, integrity, transaction or preservation fail.

    The caller must stop all database users first. Backup and inspection precede
    any DDL in one source transaction; failures roll back replacement. Backup
    files, including a partial failed backup, are retained for operator inspection.
    No Windows protected-store API is called. Re-running needs a new backup path.
    """
    database = database.resolve(strict=True)
    backup = backup.resolve()
    source_root = Path(__file__).resolve().parents[4]
    if not database.is_file() or backup == database or backup.is_relative_to(source_root):
        raise ValueError("Select an existing database and a new backup outside the source checkout")
    with closing(SQLiteAdapter(database, existing_only=True)) as adapter:
        with adapter.transaction() as connection:
            # Reserve the destination exclusively: sqlite3.connect alone could
            # overwrite an existing database supplied as the backup destination.
            # Anchor a read snapshot so backup and subsequent inspection agree.
            connection.execute("SELECT name FROM sqlite_master LIMIT 1").fetchone()
            with backup.open("xb"):
                pass
            with closing(sqlite3.connect(backup.as_uri() + "?mode=rw", uri=True, autocommit=True)) as target:
                connection.backup(target)
                _check_integrity(target)
            state = project_schema_state(connection)
            before = _related_snapshot(connection)
            _check_integrity(connection)
            count = connection.execute("SELECT count(*) FROM projects").fetchone()[0]
            journal = connection.execute("PRAGMA journal_mode").fetchone()[0]
            if state == "preliminary":
                extras = connection.execute("SELECT name FROM sqlite_master WHERE tbl_name = 'projects' COLLATE NOCASE AND sql IS NOT NULL AND type != 'table'").fetchall()
                children = []
                for (table,) in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
                    quoted = '"' + table.replace('"', '""') + '"'
                    children.extend(row for row in connection.execute(f"PRAGMA foreign_key_list({quoted})") if row[2].casefold() == "projects")
                if extras or children:
                    raise sqlite3.DatabaseError("Preliminary Projects have unsupported indexes, triggers or dependents")
            if state == "preliminary":
                connection.execute("DROP TABLE projects")
                connection.execute(PROJECT_SCHEMA)
            require_current_schema(connection)
            if state == "preliminary" and connection.execute("SELECT count(*) FROM projects").fetchone() != (0,):
                raise sqlite3.DatabaseError("Replaced Project table is not empty")
            if _related_snapshot(connection) != before or connection.execute("PRAGMA journal_mode").fetchone()[0] != journal:
                raise sqlite3.DatabaseError("Unrelated database state changed")
            _check_integrity(connection)
    return {"database": str(database), "backup": str(backup), "result": "replaced" if state == "preliminary" else "already-current", "previous_project_count": count}


def main() -> None:
    """Parse deliberate operator inputs and print a non-secret replacement receipt.

    Required acknowledgement never substitutes for stopping applications, checking
    the selected paths or Owner authority. Errors propagate and result in failure.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("--backup", required=True, type=Path)
    parser.add_argument("--replace-obsolete-projects", required=True, action="store_true")
    args = parser.parse_args()
    print(json.dumps(replace_project_table(args.database, args.backup), indent=2))


if __name__ == "__main__":
    main()
