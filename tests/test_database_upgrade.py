"""Real isolated SQLite upgrade tests; no provider or protected-store operations."""

from tests.transaction_fakes import NoopTransactions

import json
import sqlite3
import subprocess
import sys
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import UUID

from fastapi.testclient import TestClient

from src.backend.infrastructure.adapters.sqlite.sqlite_adapter import SQLiteAdapter
from src.backend.infrastructure.database.github_authorization_db import GithubAuthorizationDB
from src.backend.infrastructure.database.project_db import ProjectDB
from src.backend.infrastructure.database.project_schema import PRELIMINARY_PROJECT_SCHEMA, PASS1_PROJECT_SCHEMA
from src.backend.infrastructure.database.repo_account_db import RepoAccountDB
from src.backend.infrastructure.database.upgrade_database import (
    SOURCE_ACCOUNT_SCHEMA, SOURCE_BINDING_SCHEMA, upgrade_database, _target_schemas,
)
from src.backend.services.api.project_api import create_app
from src.backend.services.project_service import ProjectService


class DatabaseUpgradeTests(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "selected #% 雪.sqlite3"
        self.backup = Path(self.folder.name) / "before.sqlite3"
        self.account_uid = UUID(int=2)
        self.source("pre-add-project")

    def source(self, state):
        if self.path.exists():
            self.path.unlink()
        with closing(SQLiteAdapter(self.path)) as adapter:
            with adapter.transaction() as connection:
                connection.execute(SOURCE_ACCOUNT_SCHEMA)
                connection.execute(SOURCE_BINDING_SCHEMA)
                connection.execute(PRELIMINARY_PROJECT_SCHEMA if state == "pre-add-project" else PASS1_PROJECT_SCHEMA)
                for number, refresh_state in enumerate(("ready", "refreshing", "attention"), 2):
                    owner = str(UUID(int=number))
                    connection.execute("INSERT INTO repo_accounts VALUES (?, ?, ?, ?, ?)", (owner, number * 10, f"synthetic-{number}", "user", "Retain 雪"))
                    connection.execute("INSERT INTO repo_account_authorizations VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (owner, 10, 8, number, "Iv-fixture", str(UUID(int=100 + number)), 100_000.0, refresh_state))
                if state == "pre-add-project":
                    connection.execute("INSERT INTO projects VALUES (?, ?, ?, ?)", (str(UUID(int=1)), "Preliminary", "Discardable", "owner/repo"))
                else:
                    for number, repository_id in enumerate((9007199254740993, 2**63 - 1), 50):
                        connection.execute("INSERT INTO projects VALUES (?, ?, ?, ?, ?, ?)", (str(UUID(int=number)), str(self.account_uid), repository_id, f"synthetic-2/repo-{number}", "Retain Project", "Retain description"))

    def snapshot(self, path=None):
        with closing(SQLiteAdapter(path or self.path, read_only=True)) as adapter:
            with adapter.transaction() as connection:
                schemas = connection.execute("SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name").fetchall()
                tables = [row[1] for row in schemas if row[0] == "table"]
                rows = {name: connection.execute('SELECT * FROM "' + name.replace('"', '""') + '"').fetchall() for name in tables}
                return {"schema": schemas, "rows": rows, "journal": connection.execute("PRAGMA journal_mode").fetchone()[0]}

    def command(self, backup=None, acknowledgement=True):
        command = [sys.executable, "-m", "src.backend.infrastructure.database.upgrade_database", "--database", str(self.path), "--backup", str(backup or self.backup)]
        if acknowledgement:
            command.append("--upgrade-record-identities")
        return subprocess.run(command, capture_output=True, text=True, encoding="utf-8")

    def test_pre_add_project_cli_preserves_accounts_bindings_and_discards_only_preliminary_projects(self):
        before = self.snapshot()
        process = self.command()
        self.assertEqual(process.returncode, 0, process.stderr)
        receipt = json.loads(process.stdout)
        self.assertEqual(receipt["starting_state"], "pre-add-project")
        self.assertEqual(receipt["counts"], {"projects": 0, "repo_accounts": 3, "repo_account_authorizations": 3})
        self.assertEqual(receipt["discarded_preliminary_projects"], 1)
        self.assertEqual(self.snapshot(self.backup), before)
        after = self.snapshot()
        self.assertEqual(after["rows"]["repo_accounts"], before["rows"]["repo_accounts"])
        self.assertEqual([row[1:] for row in after["rows"]["repo_account_authorizations"]], before["rows"]["repo_account_authorizations"])
        self.assertTrue(all(UUID(row[0]).version == 4 for row in after["rows"]["repo_account_authorizations"]))
        self.assertEqual(len({row[0] for row in after["rows"]["repo_account_authorizations"]}), 3)
        self.assertEqual(after["rows"]["projects"], [])

    def test_pass1_projects_preserve_all_uuids_fields_and_exact_numeric_ids(self):
        self.source("pass1")
        before = self.snapshot()
        receipt = upgrade_database(self.path, self.backup)
        self.assertEqual(receipt["starting_state"], "pass1")
        after = self.snapshot()
        self.assertEqual(after["rows"]["projects"], before["rows"]["projects"])
        self.assertEqual(receipt["discarded_preliminary_projects"], 0)
        with closing(SQLiteAdapter(self.path)) as adapter:
            projects = ProjectService(ProjectDB(adapter, initialize_schema=False), transactions=NoopTransactions()).list()
            self.assertEqual([project.github_repository_id for project in projects], [9007199254740993, 2**63-1])
            self.assertEqual([str(project.uid) for project in projects], [str(UUID(int=50)), str(UUID(int=51))])

    def test_current_repeat_uses_no_ddl_or_uuid_generation_and_preserves_new_project_and_bytes(self):
        upgrade_database(self.path, self.backup)
        with closing(SQLiteAdapter(self.path)) as adapter:
            created = ProjectService(ProjectDB(adapter, initialize_schema=False), transactions=NoopTransactions()).create(repo_account_uid=self.account_uid, github_repository_id=9007199254740993, github_repository="synthetic-2/new", name="Registered", description="Retain")
        before = self.snapshot()
        bytes_before = self.path.read_bytes(), self.path.stat().st_mtime_ns
        second = Path(self.folder.name) / "current-backup.sqlite3"
        with patch("src.backend.infrastructure.database.upgrade_database.uuid4", side_effect=AssertionError("UUID regenerated")):
            receipt = upgrade_database(self.path, second)
        self.assertEqual(receipt["result"], "already-current")
        self.assertEqual(self.snapshot(), before)
        self.assertEqual((self.path.read_bytes(), self.path.stat().st_mtime_ns), bytes_before)
        self.assertEqual(self.snapshot(second), before)
        with closing(SQLiteAdapter(self.path)) as adapter:
            self.assertEqual(ProjectService(ProjectDB(adapter, initialize_schema=False), transactions=NoopTransactions()).get(created.uid), created)

    def test_binding_uid_survives_reconnect_claim_refresh_and_late_completion(self):
        upgrade_database(self.path, self.backup)
        with closing(SQLiteAdapter(self.path)) as adapter:
            bindings = GithubAuthorizationDB(adapter, initialize_schema=False)
            first = bindings.get(self.account_uid)
            self.assertTrue(bindings.claim_refresh(self.account_uid, first.credential_key))
            self.assertEqual(bindings.get(self.account_uid).uid, first.uid)
            reconnected = replace(first, credential_key=str(UUID(int=999)))
            bindings.save(reconnected)
            self.assertEqual(bindings.get(self.account_uid), reconnected)
            self.assertFalse(bindings.finish_refresh(self.account_uid, first.credential_key, succeeded=True))
            self.assertEqual(bindings.get(self.account_uid).uid, first.uid)
            with self.assertRaises(ValueError):
                bindings.save(replace(first, uid=UUID(int=99)))
            self.assertEqual(bindings.get(self.account_uid), reconnected)

    def test_target_primary_keys_unique_foreign_keys_and_integrity_are_real_sqlite_constraints(self):
        upgrade_database(self.path, self.backup)
        with closing(SQLiteAdapter(self.path)) as adapter:
            with adapter.transaction() as connection:
                for table in ("projects", "repo_accounts", "repo_account_authorizations"):
                    columns = connection.execute(f"PRAGMA table_info({table})").fetchall()
                    self.assertEqual([(column[1], column[2], column[3], column[5]) for column in columns if column[5]], [("uid", "TEXT", 1, 1)])
                self.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone(), (1,))
                self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
                self.assertEqual(connection.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
            for sql in ("UPDATE repo_accounts SET uid=NULL", "UPDATE repo_account_authorizations SET uid=NULL", "DELETE FROM repo_accounts"):
                with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError):
                    with adapter.transaction() as connection:
                        connection.execute(sql)

    def test_failure_after_rebuild_rolls_back_the_whole_source_graph(self):
        before = self.snapshot()
        with patch("src.backend.infrastructure.database.upgrade_database._verify_final", side_effect=sqlite3.DatabaseError("post-DDL failure")):
            with self.assertRaises(sqlite3.DatabaseError):
                upgrade_database(self.path, self.backup)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.snapshot(self.backup), before)

    def test_unknown_partial_or_extra_schema_is_rejected_and_backup_retained(self):
        for index, sql in enumerate(("ALTER TABLE projects ADD COLUMN unknown TEXT", "CREATE TABLE notes (project_id TEXT REFERENCES Projects(id) ON DELETE CASCADE)", "CREATE TRIGGER unexpected AFTER INSERT ON projects BEGIN SELECT 1; END", "CREATE INDEX unknown ON projects(name)", "DROP TABLE repo_account_authorizations")):
            self.source("pre-add-project")
            with closing(SQLiteAdapter(self.path)) as adapter:
                with adapter.transaction() as connection:
                    connection.execute(sql)
            before = self.snapshot()
            backup = Path(self.folder.name) / f"unknown-{index}.sqlite3"
            with self.subTest(sql=sql), self.assertRaises(sqlite3.DatabaseError):
                upgrade_database(self.path, backup)
            self.assertEqual(self.snapshot(), before)
            self.assertEqual(self.snapshot(backup), before)

    def test_schema_recognition_preserves_token_boundaries_and_identifier_content(self):
        for index, column in enumerate(("nameTEXTNOTNULL", "nameifnotexists TEXT NOT NULL", "name\u00a0TEXT\u00a0NOT\u00a0NULL")):
            self.source("pre-add-project")
            with closing(SQLiteAdapter(self.path)) as adapter:
                with adapter.transaction() as connection:
                    connection.execute("DROP TABLE projects")
                    connection.execute(PRELIMINARY_PROJECT_SCHEMA.replace("name TEXT NOT NULL", column))
            before = self.snapshot()
            with self.subTest(column=column), self.assertRaises(sqlite3.DatabaseError):
                upgrade_database(self.path, Path(self.folder.name) / f"identifier-{index}.sqlite3")
            self.assertEqual(self.snapshot(), before)

    def test_mixed_uid_and_id_table_graph_is_not_guessed(self):
        with closing(SQLiteAdapter(self.path)) as adapter:
            with adapter.transaction() as connection:
                connection.execute("DROP TABLE repo_account_authorizations")
                connection.execute(_target_schemas()["repo_account_authorizations"])
        before = self.snapshot()
        with self.assertRaises(sqlite3.DatabaseError):
            upgrade_database(self.path, self.backup)
        self.assertEqual(self.snapshot(), before)

    def test_invalid_record_or_dangling_relationship_fails_without_upgrade(self):
        for index, sql in enumerate(("UPDATE repo_accounts SET id='BROKEN' WHERE github_id=20", "UPDATE repo_account_authorizations SET account_id='00000000-0000-0000-0000-000000000099' WHERE account_id='00000000-0000-0000-0000-000000000002'", "UPDATE repo_account_authorizations SET credential_key='invalid' WHERE account_id='00000000-0000-0000-0000-000000000002'", "UPDATE repo_account_authorizations SET credential_key='00000000-0000-0000-0000-0000000000AA' WHERE account_id='00000000-0000-0000-0000-000000000002'")):
            self.source("pre-add-project")
            # Only this deliberately corrupted test fixture uses sqlite3 defaults;
            # the production adapter never disables foreign-key enforcement.
            with closing(sqlite3.connect(self.path, autocommit=True)) as connection:
                connection.execute(sql)
            before = self.snapshot()
            with self.subTest(sql=sql), self.assertRaises((sqlite3.Error, ValueError)):
                upgrade_database(self.path, Path(self.folder.name) / f"invalid-{index}.sqlite3")
            self.assertEqual(self.snapshot(), before)

    def test_invalid_registered_project_is_not_discarded_under_preliminary_permission(self):
        self.source("pass1")
        with closing(SQLiteAdapter(self.path)) as adapter:
            with adapter.transaction() as connection:
                connection.execute("UPDATE projects SET name='   '")
        before = self.snapshot()
        with self.assertRaises(ValueError):
            upgrade_database(self.path, self.backup)
        self.assertEqual(self.snapshot(), before)

    def test_existing_backup_missing_directory_and_same_database_path_are_safe_failures(self):
        before = self.snapshot()
        self.backup.write_bytes(b"preserve existing backup")
        for destination in (self.backup, Path(self.folder.name) / "missing" / "backup.sqlite3"):
            with self.subTest(destination=destination), self.assertRaises(OSError):
                upgrade_database(self.path, destination)
        with self.assertRaises(ValueError):
            upgrade_database(self.path, self.path)
        self.assertEqual(self.backup.read_bytes(), b"preserve existing backup")
        self.assertEqual(self.snapshot(), before)

    def test_missing_database_is_not_created(self):
        missing = Path(self.folder.name) / "missing.sqlite3"
        with self.assertRaises(FileNotFoundError):
            upgrade_database(missing, self.backup)
        self.assertFalse(missing.exists())

    def test_journal_setting_is_preserved(self):
        with closing(sqlite3.connect(self.path, autocommit=True)) as connection:
            self.assertEqual(connection.execute("PRAGMA journal_mode=WAL").fetchone(), ("wal",))
        upgrade_database(self.path, self.backup)
        with closing(SQLiteAdapter(self.path)) as adapter:
            with adapter.transaction() as connection:
                self.assertEqual(connection.execute("PRAGMA journal_mode").fetchone(), ("wal",))

    def test_legacy_repository_reads_do_not_upgrade_and_runtime_rejects_sqlite(self):
        before = self.path.read_bytes(), self.path.stat().st_mtime_ns
        with closing(SQLiteAdapter(self.path)) as adapter:
            with self.assertRaises(sqlite3.Error):
                ProjectDB(adapter)
            with self.assertRaises(sqlite3.Error):
                RepoAccountDB(adapter, initialize_schema=False).list()
        with self.assertRaises(ValueError):
            create_app(self.path)
        self.assertEqual((self.path.read_bytes(), self.path.stat().st_mtime_ns), before)

    def test_cli_requires_deliberate_acknowledgement(self):
        before = self.snapshot()
        process = self.command(acknowledgement=False)
        self.assertNotEqual(process.returncode, 0)
        self.assertFalse(self.backup.exists())
        self.assertEqual(self.snapshot(), before)
