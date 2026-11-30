"""Real SQLite checks for the existing Project service and storage contract."""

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
from src.backend.services.models.project import ProjectCreate, ProjectModel
from src.backend.services.contracts.project_repository import ProjectRepository
from src.backend.domain.errors.project import ProjectNotFoundError
from src.backend.services.project_service import ProjectService


class SQLiteProjectRepositoryTests(unittest.TestCase):
    def setUp(self):
        self.adapter = SQLiteAdapter(":memory:")
        self.addCleanup(self.adapter.close)
        self.repository = ProjectDB(adapter=self.adapter)
        repository: ProjectRepository = self.repository
        self.service = ProjectService(repository=repository)
        self.input = ProjectCreate(name="Example", description="", github_repository="owner/repo")

    def test_service_create_and_get_with_domain_storage(self):
        result = self.service.create(self.input)
        self.assertIsInstance(result, ProjectModel)
        self.assertEqual(self.service.get(result.id), result)
        self.assertEqual(
            self.repository.get(result.id), Project(result.id, "Example", "", "owner/repo")
        )

    def test_field_based_creation_and_multiple_operations_share_in_memory_database(self):
        first = self.service.create(**self.input.model_dump())
        second = self.service.create(self.input)
        self.assertNotEqual(first.id, second.id)
        self.assertCountEqual(self.service.list(), (first, second))
        self.assertIsInstance(self.service.list(), tuple)
        self.assertTrue(all(isinstance(project, Project) for project in self.repository.list()))

    def test_empty_list_and_missing_get(self):
        self.assertEqual(self.service.list(), ())
        self.assertIsNone(self.service.get(UUID(int=1)))
        self.assertIsNone(self.repository.get(UUID(int=1)))

    def test_update_preserves_id_and_replaces_all_descriptive_fields(self):
        created = self.service.create(self.input)
        original = self.repository.get(created.id)
        replacement = ProjectCreate(name="New", description="Changed", github_repository="new/repo")
        updated = self.service.update(created.id, replacement)
        self.assertEqual(updated.id, created.id)
        self.assertEqual(updated.model_dump(exclude={"id"}), replacement.model_dump())
        self.assertEqual(self.service.get(created.id), updated)
        self.assertEqual(original, Project(created.id, "Example", "", "owner/repo"))
        self.assertEqual(self.repository.get(created.id), replace(original, **replacement.model_dump()))

    def test_service_delete_removes_only_selected_project(self):
        first = self.service.create(self.input)
        second = self.service.create(self.input)
        self.assertIsNone(self.service.delete(first.id))
        self.assertIsNone(self.service.get(first.id))
        self.assertEqual(self.service.list(), (second,))

    def test_service_missing_update_and_delete_keep_existing_error_behavior(self):
        with self.assertRaises(ProjectNotFoundError):
            self.service.update(UUID(int=1), self.input)
        with self.assertRaises(ProjectNotFoundError):
            self.service.delete(UUID(int=1))
        self.assertEqual(self.service.list(), ())

    def test_repository_delete_reports_whether_a_record_existed(self):
        created = self.service.create(self.input)
        self.assertIs(self.repository.delete(created.id), True)
        self.assertIs(self.repository.delete(created.id), False)

    def test_uuid_is_stored_as_canonical_text_and_reconstructed(self):
        project = Project(UUID("ABCD1234-5678-4000-8000-123456789ABC"), "Name", "", "owner/repo")
        self.repository.add(project)
        with self.adapter.transaction() as connection:
            stored_id, storage_type = connection.execute("SELECT id, typeof(id) FROM projects").fetchone()
        self.assertEqual(stored_id, "abcd1234-5678-4000-8000-123456789abc")
        self.assertEqual(storage_type, "text")
        restored = self.repository.get(project.id)
        self.assertIsInstance(restored.id, UUID)
        self.assertEqual(restored, project)

    def test_parameters_preserve_quotes_unicode_and_sql_like_text(self):
        values = ProjectCreate(
            name="Example'); DROP TABLE projects; --",
            description="  O'Brien\n雪\x00  ",
            github_repository="o'wner/repo",
        )
        created = self.service.create(values)
        self.assertEqual(self.service.get(created.id), created)
        changed = ProjectCreate(name="雪 ' ?", description="", github_repository="new/repo'--")
        updated = self.service.update(created.id, changed)
        self.assertEqual(self.service.get(created.id), updated)
        self.assertEqual(self.service.list(), (updated,))
        self.assertIsNone(self.service.delete(created.id))

    def test_duplicate_uuid_is_rejected_without_replacing_original(self):
        created = self.service.create(self.input)
        original = self.repository.get(created.id)
        with self.assertRaises(sqlite3.IntegrityError):
            self.repository.add(replace(original, name="Replacement"))
        self.assertEqual(self.repository.get(created.id), original)
        next_project = self.service.create(self.input)
        self.assertCountEqual(self.service.list(), (created, next_project))

    def test_save_missing_record_raises_without_inserting(self):
        with self.assertRaises(LookupError):
            self.repository.save(Project(UUID(int=1), "Missing", "", "owner/repo"))
        self.assertEqual(self.repository.list(), ())

    def test_schema_initialization_is_repeatable_and_creates_only_projects(self):
        created = self.service.create(self.input)
        reopened_repository = ProjectDB(adapter=self.adapter)
        self.assertEqual(reopened_repository.get(created.id), self.repository.get(created.id))
        with self.adapter.transaction() as connection:
            tables = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
            columns = connection.execute("PRAGMA table_info(projects)").fetchall()
        self.assertEqual(tables, [("projects",)])
        self.assertEqual([column[1:3] for column in columns], [
            ("id", "TEXT"), ("name", "TEXT"), ("description", "TEXT"), ("github_repository", "TEXT")
        ])

    def test_sql_failure_rolls_back_all_writes_in_transaction(self):
        created = self.service.create(self.input)
        other_id = UUID(int=1)
        with self.assertRaises(sqlite3.IntegrityError):
            with self.adapter.transaction() as connection:
                connection.execute("UPDATE projects SET name = ? WHERE id = ?", ("Changed", str(created.id)))
                connection.execute(
                    "INSERT INTO projects VALUES (?, ?, ?, ?)",
                    (str(other_id), "Other", "", "owner/repo"),
                )
                connection.execute(
                    "INSERT INTO projects VALUES (?, ?, ?, ?)",
                    (str(created.id), "Duplicate", "", "owner/repo"),
                )
        self.assertEqual(self.service.get(created.id), created)
        self.assertIsNone(self.service.get(other_id))
        self.assertIsInstance(self.service.create(self.input), ProjectModel)

    def test_non_sql_exception_rolls_back_transaction(self):
        created = self.service.create(self.input)
        with self.assertRaisesRegex(RuntimeError, "abort"):
            with self.adapter.transaction() as connection:
                connection.execute("DELETE FROM projects WHERE id = ?", (str(created.id),))
                raise RuntimeError("abort")
        self.assertEqual(self.service.get(created.id), created)

    def test_nested_scope_is_rejected_without_committing_outer_writes(self):
        created = self.service.create(self.input)
        with self.assertRaisesRegex(RuntimeError, "Nested"):
            with self.adapter.transaction() as connection:
                connection.execute("DELETE FROM projects WHERE id = ?", (str(created.id),))
                with self.adapter.transaction():
                    self.fail("nested transaction was admitted")
        self.assertEqual(self.service.get(created.id), created)

    def test_read_only_database_propagates_write_failures_without_success(self):
        created = self.service.create(self.input)
        with self.adapter.transaction() as connection:
            connection.execute("PRAGMA query_only = ON")
        operations = (
            lambda: self.service.create(self.input),
            lambda: self.service.update(created.id, self.input),
            lambda: self.service.delete(created.id),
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
            lambda: self.repository.save(Project(UUID(int=1), "Missing", "", "owner/repo")),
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


class SQLiteFilePersistenceTests(unittest.TestCase):
    def test_file_backed_crud_persists_across_explicit_close_and_reopen(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "projects.sqlite3"
            with closing(SQLiteAdapter(path)) as adapter:
                service = ProjectService(repository=ProjectDB(adapter=adapter))
                first = service.create(name="First", description="", github_repository="owner/repo")
                second = service.create(name="Second", description="", github_repository="owner/repo")
            with closing(SQLiteAdapter(path)) as adapter:
                service = ProjectService(repository=ProjectDB(adapter=adapter))
                self.assertCountEqual(service.list(), (first, second))
                updated = service.update(first.id, ProjectCreate(
                    name="Updated", description="Retained", github_repository="new/repo"
                ))
                self.assertIsNone(service.delete(second.id))
            with closing(SQLiteAdapter(path)) as adapter:
                service = ProjectService(repository=ProjectDB(adapter=adapter))
                self.assertEqual(service.get(first.id), updated)
                self.assertIsNone(service.get(second.id))
                self.assertEqual(service.list(), (updated,))

    def test_commit_failure_is_propagated_and_rolled_back(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "projects.sqlite3"
            with closing(SQLiteAdapter(path)) as writer, closing(SQLiteAdapter(path)) as reader:
                service = ProjectService(repository=ProjectDB(adapter=writer))
                original = service.create(name="Original", description="", github_repository="owner/repo")
                with writer.transaction() as connection:
                    connection.execute("PRAGMA busy_timeout = 0")
                with reader.transaction() as connection:
                    connection.execute("SELECT * FROM projects").fetchall()
                    with self.assertRaisesRegex(sqlite3.OperationalError, "locked"):
                        service.create(name="Uncommitted", description="", github_repository="owner/repo")
                self.assertEqual(service.list(), (original,))
                created = service.create(name="After rollback", description="", github_repository="owner/repo")
                self.assertCountEqual(service.list(), (original, created))

    def test_invalid_database_path_surfaces_connection_failure(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "missing-parent" / "projects.sqlite3"
            with self.assertRaises(sqlite3.OperationalError):
                SQLiteAdapter(path)
            self.assertFalse(path.exists())
