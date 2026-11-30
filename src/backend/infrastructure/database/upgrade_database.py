"""Explicitly upgrade the three recognized Lighthouse database schema graphs.

This operator-only boundary backs up the selected existing file, preserves account
UUIDs/credential references and assigns independent binding UUIDs once. It never
accesses the credential store or runs during normal application access.
"""

import argparse
import json
import math
import sqlite3
from contextlib import closing
from dataclasses import asdict
from pathlib import Path
from uuid import UUID, uuid4

from src.backend.domain.project import Project
from src.backend.domain.repo_account import RepoAccount
from src.backend.infrastructure.adapters.sqlite.sqlite_adapter import SQLiteAdapter
from src.backend.infrastructure.database.github_authorization_db import GithubAuthorizationDB
from src.backend.infrastructure.database.project_db import ProjectDB
from src.backend.infrastructure.database.project_schema import (
    PRELIMINARY_PROJECT_SCHEMA, PASS1_PROJECT_SCHEMA, normalized_schema,
)
from src.backend.infrastructure.database.repo_account_db import RepoAccountDB
from src.backend.services.models.project import ProjectCreate, ProjectModel, ProjectUpdate
from src.backend.services.models.repo_account import RepoAccountModel


SOURCE_ACCOUNT_SCHEMA = "CREATE TABLE repo_accounts (\n                        id TEXT PRIMARY KEY,\n                        github_id INTEGER NOT NULL UNIQUE,\n                        login TEXT NOT NULL,\n                        account_type TEXT NOT NULL\n                            CHECK (account_type IN ('user', 'organization')),\n                        label TEXT NOT NULL DEFAULT ''\n                    )"
SOURCE_BINDING_SCHEMA = "CREATE TABLE repo_account_authorizations (\n                    account_id TEXT PRIMARY KEY REFERENCES repo_accounts(id),\n                    github_user_id INTEGER NOT NULL,\n                    github_app_id INTEGER NOT NULL,\n                    installation_id INTEGER NOT NULL,\n                    client_id TEXT NOT NULL,\n                    credential_key TEXT NOT NULL UNIQUE,\n                    authorized_at REAL NOT NULL,\n                    refresh_state TEXT NOT NULL DEFAULT 'ready'\n                        CHECK (refresh_state IN ('ready', 'refreshing', 'attention'))\n                )"


def _schemas(connection: sqlite3.Connection) -> dict[str, str]:
    """Read the complete supported table graph, rejecting unknown schema objects.

    Extra tables, views, triggers or explicit indexes require operator investigation.
    SQLite's automatically owned uniqueness indexes remain permitted. This strict
    inventory prevents unapproved dependent data from being affected by replacement.
    """
    objects = connection.execute("SELECT type,name,tbl_name,sql FROM sqlite_master").fetchall()
    tables = {row[1]: row[3] for row in objects if row[0] == "table"}
    expected = {"projects", "repo_accounts", "repo_account_authorizations"}
    if set(tables) != expected or any(row[0] != "table" and (row[0] != "index" or row[3] is not None) for row in objects):
        raise sqlite3.DatabaseError("Database contains unsupported or incomplete schema objects")
    return tables


def _target_schemas() -> dict[str, str]:
    """Obtain canonical target DDL from existing persistence owners in isolated memory."""
    with closing(SQLiteAdapter(":memory:")) as adapter:
        RepoAccountDB(adapter)
        GithubAuthorizationDB(adapter)
        ProjectDB(adapter)
        with adapter.transaction() as connection:
            return _schemas(connection)


def _state(actual: dict[str, str], target: dict[str, str]) -> str:
    """Recognize a complete source graph; mixed, partial and unknown DDL fails safely."""
    candidates = {
        "pre-add-project": {"projects": PRELIMINARY_PROJECT_SCHEMA, "repo_accounts": SOURCE_ACCOUNT_SCHEMA, "repo_account_authorizations": SOURCE_BINDING_SCHEMA},
        "pass1": {"projects": PASS1_PROJECT_SCHEMA, "repo_accounts": SOURCE_ACCOUNT_SCHEMA, "repo_account_authorizations": SOURCE_BINDING_SCHEMA},
        "current": target,
    }
    for state, schemas in candidates.items():
        if all(normalized_schema(actual[name]) == normalized_schema(sql) for name, sql in schemas.items()):
            return state
    raise sqlite3.DatabaseError("Database schema graph is unknown or partially upgraded")


def _uuid_text(value: str) -> UUID:
    """Validate canonical existing UUID text without renaming or regenerating identity."""
    try:
        uid = UUID(value)
        if str(uid) != value:
            raise ValueError
        return uid
    except (ValueError, TypeError, AttributeError):
        raise sqlite3.DataError("Stored UUID is not canonical text") from None


def _records(connection: sqlite3.Connection, state: str) -> dict:
    """Validate source records/relationships and retain exact metadata for preservation.

    No protected-store access or UUID generation occurs here. Preliminary Projects
    are validated as their four-field records; Pass 1/current Projects must be fully
    preservable through current native/service representations or the upgrade stops.
    """
    key = "uid" if state == "current" else "id"
    accounts = {}
    for row in connection.execute(f"SELECT * FROM repo_accounts ORDER BY {key}"):
        native = RepoAccount(_uuid_text(row[0]), *row[1:])
        if RepoAccountModel.model_validate(native).model_dump() != asdict(native):
            raise sqlite3.DataError("Stored owner metadata is not canonical")
        accounts[row[0]] = row
    bindings = {}
    for row in connection.execute("SELECT * FROM repo_account_authorizations"):
        metadata = row[1:] if state == "current" else row
        if state == "current":
            _uuid_text(row[0])
        _uuid_text(metadata[0])
        _uuid_text(metadata[5])
        if metadata[0] not in accounts or any(type(metadata[index]) is not int or not 0 < metadata[index] <= 2**63 - 1 for index in (1, 2, 3)) or not isinstance(metadata[4], str) or not metadata[4] or type(metadata[6]) not in (int, float) or not math.isfinite(metadata[6]) or metadata[6] <= 0 or metadata[7] not in ("ready", "refreshing", "attention"):
            raise sqlite3.DataError("Stored authorization metadata is invalid")
        bindings[metadata[0]] = row
    projects = {}
    for row in connection.execute(f"SELECT * FROM projects ORDER BY {key}"):
        _uuid_text(row[0])
        if state == "pre-add-project":
            descriptive = ProjectUpdate(name=row[1], description=row[2])
            if descriptive.model_dump() != {"name": row[1], "description": row[2]} or not isinstance(row[3], str) or ProjectCreate.validate_github_repository(row[3]) != row[3]:
                raise sqlite3.DataError("Preliminary Project metadata is invalid")
        else:
            native = Project(_uuid_text(row[0]), _uuid_text(row[1]), *row[2:])
            if row[1] not in accounts or ProjectModel.model_validate(native).model_dump() != asdict(native):
                raise sqlite3.DataError("Registered Project cannot be safely preserved")
        projects[row[0]] = row
    return {"accounts": accounts, "bindings": bindings, "projects": projects}


def _integrity(connection: sqlite3.Connection) -> None:
    """Require SQLite integrity and FK consistency without modifying integrity settings."""
    if connection.execute("PRAGMA integrity_check").fetchall() != [("ok",)] or connection.execute("PRAGMA foreign_key_check").fetchall():
        raise sqlite3.DatabaseError("Database integrity or foreign-key check failed")


def _verify_final(connection: sqlite3.Connection, expected: dict, target: dict[str, str], journal: str) -> None:
    """Establish target DDL, exact retained records, journal mode and integrity before commit."""
    if _state(_schemas(connection), target) != "current" or _records(connection, "current") != expected or connection.execute("PRAGMA journal_mode").fetchone()[0] != journal:
        raise sqlite3.DatabaseError("Upgraded database does not match preservation evidence")
    _integrity(connection)


def upgrade_database(database: Path, backup: Path) -> dict:
    """Back up and explicitly upgrade an existing, stopped Lighthouse database.

    Args:
        database: Exact existing application file; its location/namespace is retained.
        backup: Fresh file in an existing directory outside this source checkout/Git.

    Returns:
        Non-secret source-state, resulting DDL and record-count receipt after commit.

    Raises:
        ValueError: The selected paths or stored service representations are invalid.
        OSError: Path resolution or exclusive backup creation/copy fails.
        sqlite3.Error: Schema, integrity, relationship, transaction or preservation fails.

    Callers must stop all database users first. One FK-enabled source transaction
    anchors backup/inspection and replaces children before the parent, never disabling
    integrity enforcement. Existing UUIDs and credential references are copied exactly;
    only old binding records receive application-requested uuid4 identities. A current
    graph performs no DDL, inserts or UUID generation. Any failed upgrade rolls back;
    its backup is retained, including incomplete copies if backup itself failed.
    """
    database, backup = database.resolve(strict=True), backup.resolve()
    if not database.is_file() or backup == database or backup.is_relative_to(Path(__file__).resolve().parents[4]):
        raise ValueError("Choose an existing file and a fresh backup outside the source checkout")
    target = _target_schemas()
    with closing(SQLiteAdapter(database, existing_only=True)) as adapter:
        with adapter.transaction() as connection:
            connection.execute("SELECT name FROM sqlite_master LIMIT 1").fetchone()
            with backup.open("xb"):
                pass
            with closing(sqlite3.connect(backup.as_uri() + "?mode=rw", uri=True, autocommit=True)) as destination:
                connection.backup(destination)
                _integrity(destination)
            state = _state(_schemas(connection), target)
            _integrity(connection)
            original = _records(connection, state)
            journal = connection.execute("PRAGMA journal_mode").fetchone()[0]
            expected = {"accounts": original["accounts"], "bindings": original["bindings"], "projects": {} if state == "pre-add-project" else original["projects"]}
            if state != "current":
                expected["bindings"] = {account: (str(uuid4()), *row) for account, row in original["bindings"].items()}
                # Drop children first: referenced parent UUID values never change,
                # and FK enforcement stays ON throughout this transaction.
                for name in ("projects", "repo_account_authorizations", "repo_accounts"):
                    connection.execute(f"DROP TABLE {name}")
                for name in ("repo_accounts", "repo_account_authorizations", "projects"):
                    connection.execute(target[name])
                connection.executemany("INSERT INTO repo_accounts VALUES (?, ?, ?, ?, ?)", expected["accounts"].values())
                connection.executemany("INSERT INTO repo_account_authorizations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", expected["bindings"].values())
                connection.executemany("INSERT INTO projects VALUES (?, ?, ?, ?, ?, ?)", expected["projects"].values())
            _verify_final(connection, expected, target, journal)
    return {"database": str(database), "backup": str(backup), "starting_state": state, "result": "already-current" if state == "current" else "upgraded", "discarded_preliminary_projects": len(original["projects"]) if state == "pre-add-project" else 0, "counts": {"projects": len(expected["projects"]), "repo_accounts": len(expected["accounts"]), "repo_account_authorizations": len(expected["bindings"])}, "schemas": target}


def main() -> None:
    """Require deliberate operator acknowledgement and print only a committed upgrade receipt."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--backup", type=Path, required=True)
    parser.add_argument("--upgrade-record-identities", action="store_true", required=True)
    args = parser.parse_args()
    print(json.dumps(upgrade_database(args.database, args.backup), indent=2))


if __name__ == "__main__":
    main()
