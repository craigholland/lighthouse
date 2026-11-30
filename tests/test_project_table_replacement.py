"""Exercise the explicit operator command solely against isolated SQLite files."""

import json
import sqlite3
import subprocess
import sys
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import UUID

from fastapi.testclient import TestClient

from src.backend.domain.github.authorization import AuthorizationBinding
from src.backend.infrastructure.adapters.sqlite.sqlite_adapter import SQLiteAdapter
from src.backend.infrastructure.database.github_authorization_db import GithubAuthorizationDB
from src.backend.infrastructure.database.project_db import ProjectDB
from src.backend.infrastructure.database.project_schema import PRELIMINARY_PROJECT_SCHEMA, PROJECT_SCHEMA, normalized_schema
from src.backend.infrastructure.database.replace_project_table import replace_project_table
from src.backend.services.api.project_api import create_app
from src.backend.services.project_service import ProjectService
from tests.project_fixtures import ACCOUNT_ID, provision_owner


class ProjectTableReplacementTests(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "selected #% 雪.sqlite3"
        self.backup = Path(self.folder.name) / "before.sqlite3"
        with closing(SQLiteAdapter(self.path)) as adapter:
            provision_owner(adapter)
            self.binding = AuthorizationBinding(ACCOUNT_ID, 10, 8, 11, "Iv-fixture", str(UUID(int=99)), 100_000)
            GithubAuthorizationDB(adapter).save(self.binding)
            with adapter.transaction() as connection:
                connection.execute(PRELIMINARY_PROJECT_SCHEMA)
                connection.execute("INSERT INTO projects VALUES (?, ?, ?, ?)", (str(UUID(int=1)), "Preliminary", "Discardable", "owner/repo"))
        self.before = self.snapshot(self.path)

    def snapshot(self, path):
        with closing(SQLiteAdapter(path, read_only=True)) as adapter:
            with adapter.transaction() as connection:
                return {
                    "accounts": connection.execute("SELECT * FROM repo_accounts").fetchall(),
                    "bindings": connection.execute("SELECT * FROM repo_account_authorizations").fetchall(),
                    "projects": connection.execute("SELECT * FROM projects").fetchall(),
                    "schema": connection.execute("SELECT name,sql FROM sqlite_master ORDER BY name").fetchall(),
                    "journal": connection.execute("PRAGMA journal_mode").fetchone(),
                }

    def run_command(self, backup, *, acknowledgement=True):
        command = [sys.executable, "-m", "src.backend.infrastructure.database.replace_project_table", "--database", str(self.path), "--backup", str(backup)]
        if acknowledgement:
            command.append("--replace-obsolete-projects")
        return subprocess.run(command, capture_output=True, text=True, encoding="utf-8")

    def test_documented_command_replaces_only_preliminary_projects_with_consistent_backup(self):
        process = self.run_command(self.backup)
        self.assertEqual(process.returncode, 0, process.stderr)
        receipt = json.loads(process.stdout)
        self.assertEqual(receipt["result"], "replaced")
        self.assertEqual(receipt["previous_project_count"], 1)
        self.assertEqual(self.snapshot(self.backup), self.before)
        after = self.snapshot(self.path)
        self.assertEqual(after["accounts"], self.before["accounts"])
        self.assertEqual(after["bindings"], self.before["bindings"])
        self.assertEqual(after["journal"], self.before["journal"])
        self.assertEqual(after["projects"], [])
        self.assertEqual(normalized_schema(dict(after["schema"])["projects"]), normalized_schema(PROJECT_SCHEMA))
        with closing(SQLiteAdapter(self.path)) as adapter:
            self.assertEqual(GithubAuthorizationDB(adapter, initialize_schema=False).get(ACCOUNT_ID), self.binding)
            with adapter.transaction() as connection:
                self.assertEqual(connection.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
                self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
                self.assertEqual(connection.execute("PRAGMA foreign_key_list(projects)").fetchone()[2:5], ("repo_accounts", "repo_account_id", "id"))

    def test_current_command_reexecution_retains_new_project_and_database_bytes(self):
        replace_project_table(self.path, self.backup)
        with closing(SQLiteAdapter(self.path)) as adapter:
            project = ProjectService(ProjectDB(adapter)).create(repo_account_id=ACCOUNT_ID, github_repository_id=2**63-1, github_repository="owner/new", name="Registered", description="Retain")
        before = self.path.read_bytes(), self.path.stat().st_mtime_ns
        second = Path(self.folder.name) / "current-before.sqlite3"
        process = self.run_command(second)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(json.loads(process.stdout)["result"], "already-current")
        self.assertEqual((self.path.read_bytes(), self.path.stat().st_mtime_ns), before)
        with closing(SQLiteAdapter(self.path)) as adapter:
            self.assertEqual(ProjectService(ProjectDB(adapter, initialize_schema=False)).get(project.id), project)
        self.assertEqual(self.snapshot(second), self.snapshot(self.path))

    def test_replacement_preserves_an_existing_wal_journal_setting(self):
        with closing(sqlite3.connect(self.path, autocommit=True)) as connection:
            self.assertEqual(connection.execute("PRAGMA journal_mode=WAL").fetchone(), ("wal",))
        replace_project_table(self.path, self.backup)
        with closing(SQLiteAdapter(self.path)) as adapter:
            with adapter.transaction() as connection:
                self.assertEqual(connection.execute("PRAGMA journal_mode").fetchone(), ("wal",))
                self.assertEqual(connection.execute("SELECT * FROM projects").fetchall(), [])
            self.assertEqual(GithubAuthorizationDB(adapter, initialize_schema=False).get(ACCOUNT_ID), self.binding)

    def test_failure_after_ddl_rolls_back_table_and_preserves_relationships(self):
        from src.backend.infrastructure.database.replace_project_table import _check_integrity
        calls = []
        def fail_final_check(connection):
            calls.append(True)
            _check_integrity(connection)
            if len(calls) == 3:
                raise sqlite3.DatabaseError("test-owned post-DDL failure")
        with patch("src.backend.infrastructure.database.replace_project_table._check_integrity", fail_final_check):
            with self.assertRaisesRegex(sqlite3.DatabaseError, "post-DDL"):
                replace_project_table(self.path, self.backup)
        self.assertEqual(self.snapshot(self.path), self.before)
        self.assertEqual(self.snapshot(self.backup), self.before)

    def test_existing_backup_or_missing_backup_directory_cannot_modify_database(self):
        self.backup.write_bytes(b"retain existing file")
        for destination in (self.backup, Path(self.folder.name) / "missing" / "backup.sqlite3"):
            with self.subTest(path=destination), self.assertRaises(OSError):
                replace_project_table(self.path, destination)
        self.assertEqual(self.backup.read_bytes(), b"retain existing file")
        self.assertEqual(self.snapshot(self.path), self.before)

    def test_missing_database_and_same_path_backup_are_rejected(self):
        with self.assertRaises(FileNotFoundError):
            replace_project_table(Path(self.folder.name) / "missing.sqlite3", self.backup)
        with self.assertRaises(ValueError):
            replace_project_table(self.path, self.path)
        self.assertFalse(self.backup.exists())
        self.assertEqual(self.snapshot(self.path), self.before)

    def test_unknown_project_schema_is_not_repaired(self):
        with closing(SQLiteAdapter(self.path)) as adapter:
            with adapter.transaction() as connection:
                connection.execute("ALTER TABLE projects ADD COLUMN unapproved TEXT")
        before = self.snapshot(self.path)
        with self.assertRaises(sqlite3.DatabaseError):
            replace_project_table(self.path, self.backup)
        self.assertEqual(self.snapshot(self.path), before)
        self.assertEqual(self.snapshot(self.backup), before)

    def test_schema_recognition_does_not_remove_keyword_substrings_from_identifiers(self):
        with closing(SQLiteAdapter(self.path)) as adapter:
            with adapter.transaction() as connection:
                connection.execute("ALTER TABLE projects RENAME COLUMN name TO nameifnotexists")
        before = self.snapshot(self.path)
        with self.assertRaises(sqlite3.DatabaseError):
            replace_project_table(self.path, self.backup)
        self.assertEqual(self.snapshot(self.path), before)
        self.assertEqual(self.snapshot(self.backup), before)

    def test_schema_recognition_preserves_token_boundaries_and_unicode_identifiers(self):
        for index, column in enumerate(("nameTEXTNOTNULL", "name\u00a0TEXT\u00a0NOT\u00a0NULL")):
            with self.subTest(column=column):
                with closing(SQLiteAdapter(self.path)) as adapter:
                    with adapter.transaction() as connection:
                        connection.execute("DROP TABLE projects")
                        connection.execute(PRELIMINARY_PROJECT_SCHEMA.replace("name TEXT NOT NULL", column))
                        connection.execute("INSERT INTO projects VALUES (?, ?, ?, ?)", (str(UUID(int=1)), "Retain unfamiliar record", "", "owner/repo"))
                before = self.snapshot(self.path)
                backup = Path(self.folder.name) / f"unfamiliar-{index}.sqlite3"
                with self.assertRaises(sqlite3.DatabaseError):
                    replace_project_table(self.path, backup)
                self.assertEqual(self.snapshot(self.path), before)
                self.assertEqual(self.snapshot(backup), before)

    def test_incompatible_relationship_schemas_fail_before_ddl_and_retain_backup(self):
        with closing(SQLiteAdapter(self.path)) as adapter:
            with adapter.transaction() as connection:
                connection.execute("ALTER TABLE repo_account_authorizations ADD COLUMN unapproved TEXT")
        before = self.snapshot(self.path)
        with self.assertRaises(sqlite3.DatabaseError):
            replace_project_table(self.path, self.backup)
        self.assertEqual(self.snapshot(self.path), before)

    def test_missing_relationship_table_is_not_created(self):
        with closing(SQLiteAdapter(self.path)) as adapter:
            with adapter.transaction() as connection:
                connection.execute("DROP TABLE repo_account_authorizations")
        before = self.path.read_bytes()
        with self.assertRaises(sqlite3.DatabaseError):
            replace_project_table(self.path, self.backup)
        self.assertEqual(self.path.read_bytes(), before)

    def test_unexpected_project_trigger_is_not_discarded(self):
        with closing(SQLiteAdapter(self.path)) as adapter:
            with adapter.transaction() as connection:
                connection.execute("CREATE TRIGGER unexpected AFTER INSERT ON projects BEGIN SELECT 1; END")
        before = self.snapshot(self.path)
        with self.assertRaises(sqlite3.DatabaseError):
            replace_project_table(self.path, self.backup)
        self.assertEqual(self.snapshot(self.path), before)

    def test_incoming_mixed_case_cascading_foreign_key_is_rejected_without_deleting_child(self):
        with closing(SQLiteAdapter(self.path)) as adapter:
            with adapter.transaction() as connection:
                connection.execute("CREATE TABLE notes (project_id TEXT REFERENCES Projects(id) ON DELETE CASCADE, content TEXT)")
                connection.execute("INSERT INTO notes VALUES (?, ?)", (str(UUID(int=1)), "Preserve unrelated data"))
        before = self.path.read_bytes(), self.path.stat().st_mtime_ns
        with self.assertRaises(sqlite3.DatabaseError):
            replace_project_table(self.path, self.backup)
        self.assertEqual((self.path.read_bytes(), self.path.stat().st_mtime_ns), before)
        with closing(SQLiteAdapter(self.path, read_only=True)) as adapter:
            with adapter.transaction() as connection:
                self.assertEqual(connection.execute("SELECT * FROM notes").fetchall(), [(str(UUID(int=1)), "Preserve unrelated data")])
        self.assertEqual(self.snapshot(self.backup), self.snapshot(self.path))

    def test_normal_construction_and_api_reads_do_not_replace_obsolete_table(self):
        before = self.path.read_bytes(), self.path.stat().st_mtime_ns
        with closing(SQLiteAdapter(self.path)) as adapter:
            with self.assertRaises(sqlite3.DatabaseError):
                ProjectDB(adapter)
            with self.assertRaises(sqlite3.DatabaseError):
                ProjectDB(adapter, initialize_schema=False).list()
        app = create_app(self.path)
        with TestClient(app, base_url="http://127.0.0.1") as client:
            for route in ("/api/projects", f"/api/projects/{UUID(int=1)}"):
                response = client.get(route)
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json(), {"detail":"Project database is unavailable or invalid."})
            self.assertEqual(client.get("/api/repo-accounts").status_code, 200)
        self.assertEqual((self.path.read_bytes(), self.path.stat().st_mtime_ns), before)
        self.assertEqual(self.snapshot(self.path), self.before)

    def test_command_requires_explicit_acknowledgement(self):
        process = self.run_command(self.backup, acknowledgement=False)
        self.assertNotEqual(process.returncode, 0)
        self.assertFalse(self.backup.exists())
        self.assertEqual(self.snapshot(self.path), self.before)

    def test_missing_project_table_is_not_provisioned_by_replacement(self):
        with closing(SQLiteAdapter(self.path)) as adapter:
            with adapter.transaction() as connection:
                connection.execute("DROP TABLE projects")
        before = self.path.read_bytes()
        with self.assertRaises(sqlite3.DatabaseError):
            replace_project_table(self.path, self.backup)
        self.assertEqual(self.path.read_bytes(), before)
