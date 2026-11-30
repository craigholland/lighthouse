"""Define and recognize the two explicitly supported Project table layouts.

This is Project-specific persistence policy, not a migration framework. Normal
access accepts only the current layout; recognizing the preliminary layout grants
no authority to replace it. The separate operator command owns that action.
"""

import re
import sqlite3


PROJECT_SCHEMA = """CREATE TABLE projects (
    id TEXT PRIMARY KEY NOT NULL,
    repo_account_id TEXT NOT NULL REFERENCES repo_accounts(id),
    github_repository_id INTEGER NOT NULL UNIQUE
        CHECK (typeof(github_repository_id) = 'integer' AND github_repository_id > 0),
    github_repository TEXT NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL
)"""

PRELIMINARY_PROJECT_SCHEMA = """CREATE TABLE projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    github_repository TEXT NOT NULL
)"""


def normalized_schema(sql: str) -> str:
    """Normalize casing/spacing for these controlled DDL definitions only.

    This is not general SQL equivalence. Unrecognized constraints, quoting or
    layouts require explicit operator investigation rather than destructive repair.
    """
    parts = re.findall(r"'(?:''|[^'])*'|[^']+", sql)
    case_map = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")
    # Preserve token boundaries and literals. Only SQLite ASCII whitespace/casing
    # is normalized; Unicode characters can be significant identifier content.
    normalized = "".join(part if part.startswith("'") else re.sub(r"[ \t\n\r\f]+", " ", part).translate(case_map) for part in parts)
    return normalized.strip(" \t\n\r\f;")


def project_schema_state(connection: sqlite3.Connection) -> str:
    """Recognize the current or preliminary table, rejecting absent/unknown schemas.

    Args:
        connection: Caller-owned connection and transaction; performs metadata reads.

    Returns:
        current or preliminary for the corresponding complete known DDL definition.

    Raises:
        sqlite3.DatabaseError: projects is missing, is not a table or has unknown DDL.
    """
    row = connection.execute("SELECT type, sql FROM sqlite_master WHERE name = 'projects'").fetchone()
    if row is not None and row[0] == "table":
        for state, sql in (("current", PROJECT_SCHEMA), ("preliminary", PRELIMINARY_PROJECT_SCHEMA)):
            if normalized_schema(row[1]) == normalized_schema(sql):
                return state
    raise sqlite3.DatabaseError("Project schema is missing or incompatible")


def require_current_schema(connection: sqlite3.Connection) -> None:
    """Reject obsolete Projects during ordinary access without changing storage.

    Raises:
        sqlite3.DatabaseError: Replacement is required or unapproved triggers can
            change the canonical persistence/failure behavior.
    """
    if project_schema_state(connection) != "current":
        raise sqlite3.DatabaseError("Project schema requires explicit replacement")
    if connection.execute("SELECT 1 FROM sqlite_master WHERE type = 'trigger' AND tbl_name = 'projects' COLLATE NOCASE LIMIT 1").fetchone():
        raise sqlite3.DatabaseError("Project schema contains unsupported triggers")
