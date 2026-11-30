"""Real SQLite checks for the existing Project service and storage contract."""

from tests.transaction_fakes import NoopTransactions

import sqlite3
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from src.backend.domain.project import Project
from src.backend.infrastructure.adapters.sqlite.sqlite_adapter import SQLiteAdapter
from src.backend.infrastructure.database.project_db import ProjectDB
from src.backend.services.models.project import ProjectCreate, ProjectModel, ProjectUpdate
from tests.project_fixtures import ACCOUNT_ID, provision_owner
from src.backend.services.contracts.project_repository import ProjectRepository
from src.backend.domain.errors.project import (ProjectNotFoundError, DuplicateRepositoryError, ProjectRepoAccountNotFoundError, ProjectAssociationError)
from src.backend.domain.repo_account import RepoAccount
from src.backend.infrastructure.database.repo_account_db import RepoAccountDB
from src.backend.services.project_service import ProjectService


class SQLiteProjectRepositoryTests(unittest.TestCase):
    def setUp(self):
        self.adapter = SQLiteAdapter(":memory:")
        self.addCleanup(self.adapter.close)
        provision_owner(self.adapter)
        self.repository = ProjectDB(adapter=self.adapter)
        repository: ProjectRepository = self.repository
        self.service = ProjectService(repository=repository, transactions=NoopTransactions())
        self.input = ProjectCreate(repo_account_uid=ACCOUNT_ID, github_repository_id=101, name="Example", description="", github_repository="owner/repo")

    def test_service_create_and_get_with_domain_storage(self):
        result = self.service.create(self.input)
        self.assertIsInstance(result, ProjectModel)
        self.assertEqual(self.service.get(result.uid), result)
        self.assertEqual(
            self.repository.get(result.uid), Project(result.uid, ACCOUNT_ID, 101, "owner/repo", "Example", "")
        )

    def test_field_based_creation_and_multiple_operations_share_in_memory_database(self):
        first = self.service.create(**self.input.model_dump())
        second = self.service.create(self.input.model_copy(update={"github_repository_id":102}))
        self.assertNotEqual(first.uid, second.uid)
        self.assertCountEqual(self.service.list(), (first, second))
        self.assertIsInstance(self.service.list(), tuple)
        self.assertTrue(all(isinstance(project, Project) for project in self.repository.list()))

    def test_empty_list_and_missing_get(self):
        self.assertEqual(self.service.list(), ())
        self.assertIsNone(self.service.get(UUID(int=1)))
        self.assertIsNone(self.repository.get(UUID(int=1)))

    def test_update_preserves_id_and_replaces_all_descriptive_fields(self):
        created = self.service.create(self.input)
        original = self.repository.get(created.uid)
        replacement = ProjectUpdate(name="New", description="Changed")
        updated = self.service.update(created.uid, replacement)
        self.assertEqual(updated.uid, created.uid)
        self.assertEqual(updated.model_dump(include={"name","description"}), replacement.model_dump())
        self.assertEqual(self.service.get(created.uid), updated)
        self.assertEqual(original, Project(created.uid, ACCOUNT_ID, 101, "owner/repo", "Example", ""))
        self.assertEqual(self.repository.get(created.uid), replace(original, **replacement.model_dump()))

    def test_service_delete_removes_only_selected_project(self):
        first = self.service.create(self.input)
        second = self.service.create(self.input.model_copy(update={"github_repository_id":102}))
        self.assertIsNone(self.service.delete(first.uid))
        self.assertIsNone(self.service.get(first.uid))
        self.assertEqual(self.service.list(), (second,))

    def test_service_missing_update_and_delete_keep_existing_error_behavior(self):
        with self.assertRaises(ProjectNotFoundError):
            self.service.update(UUID(int=1), ProjectUpdate(name="Example", description=""))
        with self.assertRaises(ProjectNotFoundError):
            self.service.delete(UUID(int=1))
        self.assertEqual(self.service.list(), ())

    def test_repository_delete_reports_whether_a_record_existed(self):
        created = self.service.create(self.input)
        self.assertIs(self.repository.delete(created.uid), True)
        self.assertIs(self.repository.delete(created.uid), False)

    def test_uuid_is_stored_as_canonical_text_and_reconstructed(self):
        project = Project(UUID("ABCD1234-5678-4000-8000-123456789ABC"), ACCOUNT_ID, 101, "owner/repo", "Name", "")
        self.repository.add(project)
        with self.adapter.transaction() as connection:
            stored_id, storage_type = connection.execute("SELECT uid, typeof(uid) FROM projects").fetchone()
        self.assertEqual(stored_id, "abcd1234-5678-4000-8000-123456789abc")
        self.assertEqual(storage_type, "text")
        restored = self.repository.get(project.uid)
        self.assertIsInstance(restored.uid, UUID)
        self.assertEqual(restored, project)

    def test_parameters_preserve_quotes_unicode_and_sql_like_text(self):
        values = ProjectCreate(
            repo_account_uid=ACCOUNT_ID, github_repository_id=101, name="Example'); DROP TABLE projects; --",
            description="  O'Brien\n雪\x00  ",
            github_repository="o'wner/repo",
        )
        created = self.service.create(values)
        self.assertEqual(self.service.get(created.uid), created)
        changed = ProjectUpdate(name="雪 ' ?", description="")
        updated = self.service.update(created.uid, changed)
        self.assertEqual(self.service.get(created.uid), updated)
        self.assertEqual(self.service.list(), (updated,))
        self.assertIsNone(self.service.delete(created.uid))

    def test_duplicate_uuid_is_rejected_without_replacing_original(self):
        created = self.service.create(self.input)
        original = self.repository.get(created.uid)
        with self.assertRaises(ValueError):
            self.repository.add(replace(original, github_repository_id=102, name="Replacement"))
        self.assertEqual(self.repository.get(created.uid), original)
        next_project = self.service.create(self.input.model_copy(update={"github_repository_id":102}))
        self.assertCountEqual(self.service.list(), (created, next_project))

    def test_save_missing_record_raises_without_inserting(self):
        with self.assertRaises(ProjectNotFoundError):
            self.repository.save(Project(UUID(int=1), ACCOUNT_ID, 101, "owner/repo", "Missing", ""))
        self.assertEqual(self.repository.list(), ())

    def test_schema_initialization_is_repeatable_and_creates_only_projects(self):
        created = self.service.create(self.input)
        reopened_repository = ProjectDB(adapter=self.adapter)
        self.assertEqual(reopened_repository.get(created.uid), self.repository.get(created.uid))
        with self.adapter.transaction() as connection:
            tables = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
            columns = connection.execute("PRAGMA table_info(projects)").fetchall()
        self.assertCountEqual(tables, [("repo_accounts",), ("projects",)])
        self.assertEqual([column[1:3] for column in columns], [
            ("uid", "TEXT"), ("repo_account_uid", "TEXT"), ("github_repository_id", "INTEGER"), ("github_repository", "TEXT"), ("name", "TEXT"), ("description", "TEXT")
        ])

    def test_sql_failure_rolls_back_all_writes_in_transaction(self):
        created = self.service.create(self.input)
        other_id = UUID(int=1)
        with self.assertRaises(sqlite3.IntegrityError):
            with self.adapter.transaction() as connection:
                connection.execute("UPDATE projects SET name = ? WHERE uid = ?", ("Changed", str(created.uid)))
                connection.execute(
                    "INSERT INTO projects VALUES (?, ?, ?, ?, ?, ?)",
                    (str(other_id), str(ACCOUNT_ID), 102, "owner/other", "Other", ""),
                )
                connection.execute(
                    "INSERT INTO projects VALUES (?, ?, ?, ?, ?, ?)",
                    (str(created.uid), str(ACCOUNT_ID), 103, "owner/duplicate", "Duplicate", ""),
                )
        self.assertEqual(self.service.get(created.uid), created)
        self.assertIsNone(self.service.get(other_id))
        self.assertIsInstance(self.service.create(self.input.model_copy(update={"github_repository_id":102})), ProjectModel)

    def test_non_sql_exception_rolls_back_transaction(self):
        created = self.service.create(self.input)
        with self.assertRaisesRegex(RuntimeError, "abort"):
            with self.adapter.transaction() as connection:
                connection.execute("DELETE FROM projects WHERE uid = ?", (str(created.uid),))
                raise RuntimeError("abort")
        self.assertEqual(self.service.get(created.uid), created)

    def test_nested_scope_is_rejected_without_committing_outer_writes(self):
        created = self.service.create(self.input)
        with self.assertRaisesRegex(RuntimeError, "Nested"):
            with self.adapter.transaction() as connection:
                connection.execute("DELETE FROM projects WHERE uid = ?", (str(created.uid),))
                with self.adapter.transaction():
                    self.fail("nested transaction was admitted")
        self.assertEqual(self.service.get(created.uid), created)

    def test_read_only_database_propagates_write_failures_without_success(self):
        created = self.service.create(self.input)
        with self.adapter.transaction() as connection:
            connection.execute("PRAGMA query_only = ON")
        operations = (
            lambda: self.service.create(self.input),
            lambda: self.service.update(created.uid, ProjectUpdate(name="Example", description="")),
            lambda: self.service.delete(created.uid),
        )
        for operation in operations:
            with self.subTest(operation=operation), self.assertRaises(sqlite3.OperationalError):
                operation()
        self.assertEqual(self.service.list(), (created,))

    def test_closed_connection_fails_instead_of_falling_back_to_memory(self):
        self.adapter.close()
        for operation in (
            lambda: self.service.create(self.input),
            lambda: self.service.get(UUID(int=1)),
            self.service.list,
            lambda: self.repository.save(Project(UUID(int=1), ACCOUNT_ID, 101, "owner/repo", "Missing", "")),
            lambda: self.service.delete(UUID(int=1)),
            lambda: ProjectDB(adapter=self.adapter),
        ):
            with self.subTest(operation=operation), self.assertRaises(sqlite3.ProgrammingError):
                operation()

    def test_repository_requires_an_explicit_usable_adapter(self):
        with self.assertRaises(TypeError):
            ProjectDB()
        with self.assertRaises(AttributeError):
            ProjectDB(adapter=None)

    def test_duplicate_numeric_repository_rejected_across_names_and_accounts(self):
        created = self.service.create(self.input)
        other = RepoAccount(UUID(int=3), 20, "other", "user")
        RepoAccountDB(self.adapter).add(other)
        for changes in ({"github_repository": "renamed/repo"}, {"repo_account_uid":other.uid}):
            with self.subTest(changes=changes), self.assertRaises(DuplicateRepositoryError) as raised:
                self.service.create(self.input.model_copy(update=changes))
            self.assertEqual(raised.exception.github_repository_id, created.github_repository_id)
        # Bypass ProjectDB to prove the database itself owns uniqueness.
        with self.assertRaises(sqlite3.IntegrityError):
            with self.adapter.transaction() as connection:
                connection.execute("INSERT INTO projects VALUES (?, ?, ?, ?, ?, ?)", (str(UUID(int=9)), str(other.uid), 101, "other/name", "Duplicate", ""))
        self.assertEqual(self.service.list(), (created,))

    def test_repo_account_fk_is_enabled_and_prevents_orphans_and_parent_deletion(self):
        with self.assertRaises(ProjectRepoAccountNotFoundError) as raised:
            self.service.create(self.input.model_copy(update={"repo_account_uid":UUID(int=9)}))
        self.assertEqual(raised.exception.repo_account_uid, UUID(int=9))
        created = self.service.create(self.input)
        with self.adapter.transaction() as connection:
            self.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone(), (1,))
        with self.assertRaises(sqlite3.IntegrityError):
            with self.adapter.transaction() as connection:
                connection.execute("DELETE FROM repo_accounts WHERE uid = ?", (str(ACCOUNT_ID),))
        self.assertEqual(self.service.get(created.uid), created)

    def test_reassignment_rejected_atomically_by_save(self):
        created = self.service.create(self.input)
        original = self.repository.get(created.uid)
        for changes in ({"repo_account_uid":UUID(int=3)}, {"github_repository_id":102}, {"github_repository":"owner/renamed"}):
            with self.subTest(changes=changes), self.assertRaises(ProjectAssociationError) as raised:
                self.repository.save(replace(original, name="Rejected", **changes))
            self.assertEqual(raised.exception.project_uid, original.uid)
            self.assertEqual(self.repository.get(original.uid), original)
        for value in (True, 101.0, "101"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.repository.save(replace(original, github_repository_id=value, name="Rejected"))
        self.assertEqual(self.repository.get(original.uid), original)

    def test_numeric_id_constraints_and_exact_signed_64_bit_roundtrip(self):
        for value in (1, 9007199254740993, 2**63-1):
            created = self.service.create(self.input.model_copy(update={"github_repository_id":value}))
            self.assertEqual(self.repository.get(created.uid).github_repository_id, value)
            with self.adapter.transaction() as connection:
                self.assertEqual(connection.execute("SELECT typeof(github_repository_id) FROM projects WHERE uid = ?", (str(created.uid),)).fetchone(), ("integer",))
        original = Project(UUID(int=100), ACCOUNT_ID, 5, "owner/repo", "Name", "")
        for value in (0, -1, True, 1.0, 1.5, "1", 2**63):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.repository.add(replace(original, github_repository_id=value))
        for value in (0, -1, 1.5, "bad", 1e30, None):
            with self.subTest(sql_value=value), self.assertRaises(sqlite3.IntegrityError):
                with self.adapter.transaction() as connection:
                    connection.execute("INSERT INTO projects VALUES (?, ?, ?, ?, ?, ?)", (str(original.uid), str(ACCOUNT_ID), value, "owner/raw", "Raw", ""))

    def test_unrelated_integrity_failure_is_not_duplicate_or_missing_owner(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.repository.add(Project(UUID(int=99), ACCOUNT_ID, 101, "owner/repo", None, ""))
        self.assertEqual(self.repository.list(), ())

    def test_unsupported_ignore_trigger_is_not_misclassified_as_duplicate(self):
        with self.adapter.transaction() as connection:
            connection.execute("CREATE TRIGGER reject_project BEFORE INSERT ON projects BEGIN SELECT RAISE(IGNORE); END")
        with self.assertRaises(sqlite3.DatabaseError):
            self.service.create(self.input)
        with self.adapter.transaction() as connection:
            self.assertEqual(connection.execute("SELECT * FROM projects").fetchall(), [])


class SQLiteFilePersistenceTests(unittest.TestCase):
    def test_foreign_keys_survive_reopen_and_read_only_setup_does_not_modify_file(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "keys.sqlite3"
            with closing(SQLiteAdapter(path)) as adapter:
                provision_owner(adapter)
                ProjectDB(adapter)
            before = path.read_bytes(), path.stat().st_mtime_ns
            for options in ({"existing_only":True}, {"read_only":True}):
                with closing(SQLiteAdapter(path, **options)) as adapter:
                    with adapter.transaction() as connection:
                        self.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone(), (1,))
                        self.assertFalse(connection.autocommit)
            self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), before)
    def test_file_backed_crud_persists_across_explicit_close_and_reopen(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "projects.sqlite3"
            with closing(SQLiteAdapter(path)) as adapter:
                provision_owner(adapter)
                service = ProjectService(repository=ProjectDB(adapter=adapter), transactions=NoopTransactions())
                first = service.create(repo_account_uid=ACCOUNT_ID, github_repository_id=200, name="First", description="", github_repository="owner/repo")
                second = service.create(repo_account_uid=ACCOUNT_ID, github_repository_id=201, name="Second", description="", github_repository="owner/repo")
            with closing(SQLiteAdapter(path)) as adapter:
                provision_owner(adapter)
                service = ProjectService(repository=ProjectDB(adapter=adapter), transactions=NoopTransactions())
                self.assertCountEqual(service.list(), (first, second))
                updated = service.update(first.uid, ProjectUpdate(
                    name="Updated", description="Retained"
                ))
                self.assertIsNone(service.delete(second.uid))
            with closing(SQLiteAdapter(path)) as adapter:
                provision_owner(adapter)
                service = ProjectService(repository=ProjectDB(adapter=adapter), transactions=NoopTransactions())
                self.assertEqual(service.get(first.uid), updated)
                self.assertIsNone(service.get(second.uid))
                self.assertEqual(service.list(), (updated,))

    def test_commit_failure_is_propagated_and_rolled_back(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "projects.sqlite3"
            with closing(SQLiteAdapter(path)) as writer, closing(SQLiteAdapter(path)) as reader:
                provision_owner(writer)
                service = ProjectService(repository=ProjectDB(adapter=writer), transactions=NoopTransactions())
                original = service.create(repo_account_uid=ACCOUNT_ID, github_repository_id=202, name="Original", description="", github_repository="owner/repo")
                with writer.transaction() as connection:
                    connection.execute("PRAGMA busy_timeout = 0")
                with reader.transaction() as connection:
                    connection.execute("SELECT * FROM projects").fetchall()
                    with self.assertRaisesRegex(sqlite3.OperationalError, "locked"):
                        service.create(repo_account_uid=ACCOUNT_ID, github_repository_id=203, name="Uncommitted", description="", github_repository="owner/repo")
                self.assertEqual(service.list(), (original,))
                created = service.create(repo_account_uid=ACCOUNT_ID, github_repository_id=204, name="After rollback", description="", github_repository="owner/repo")
                self.assertCountEqual(service.list(), (original, created))

    def test_invalid_database_path_surfaces_connection_failure(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "missing-parent" / "projects.sqlite3"
            with self.assertRaises(sqlite3.OperationalError):
                SQLiteAdapter(path)
            self.assertFalse(path.exists())
