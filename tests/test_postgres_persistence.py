"""Exercise actual PostgreSQL constraints, migrations and transaction mechanics."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import UUID, uuid4

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import InvalidRequestError, OperationalError
from sqlalchemy.orm import Session

from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.project import DuplicateRepositoryError, ProjectAssociationError, ProjectNotFoundError, ProjectRepoAccountNotFoundError
from src.backend.domain.github.authorization import AuthorizationBinding
from src.backend.domain.project import Project
from src.backend.domain.repo_account import RepoAccount
from src.backend.infrastructure.database.models import ProjectRecord
from src.backend.infrastructure.database.sqlalchemy.base import Base
from src.backend.infrastructure.database.sqlalchemy.transaction import SessionTransactions
from src.backend.services.models.project import ProjectUpdate
from src.backend.services.project_service import ProjectService
from tests.postgres_fixtures import PostgresTestCase, ROOT


class PostgresPersistenceTests(PostgresTestCase):
    def create_project(self, **changes):
        owner = self.owner()
        fields = dict(repo_account_uid=owner.uid, github_repository_id=2**63-1,
                      github_repository="owner/repo", name="Project", description="")
        return self.projects.create(**(fields | changes))

    def binding(self, account):
        return AuthorizationBinding(uuid4(), account.uid, 10, 8, 11, "Iv-fixture", str(uuid4()), 100000.0)

    def test_domain_orm_roundtrips_and_crud_preserve_exact_native_identity(self):
        saved = self.create_project()
        self.assertEqual(saved.uid.version, 4)
        with self.resources.transactions.transaction():
            native = self.resources.projects.get(saved.uid)
        self.assertIs(type(native), Project)
        self.assertIs(type(native.uid), UUID)
        self.assertIs(type(native.github_repository_id), int)
        self.assertEqual(native.github_repository_id, 2**63-1)
        self.assertEqual(self.projects.get(saved.uid), saved)
        updated = self.projects.update(saved.uid, ProjectUpdate(name="Changed", description="Replacement"))
        self.assertEqual((updated.uid, updated.github_repository_id), (saved.uid, saved.github_repository_id))
        self.assertEqual(native.name, "Project")
        self.assertEqual(self.projects.list(), (updated,))
        self.projects.delete(saved.uid)
        self.assertIsNone(self.projects.get(saved.uid))
        with self.assertRaises(ProjectNotFoundError): self.projects.delete(saved.uid)
        with self.assertRaises(ProjectNotFoundError): self.projects.update(saved.uid, ProjectUpdate(name="x", description=""))

    def test_global_repository_uniqueness_owner_fk_and_local_uuid_conflicts_are_distinct(self):
        saved = self.create_project()
        other = self.owner(uid=uuid4(), github_id=20)
        with self.assertRaises(DuplicateRepositoryError):
            self.projects.create(repo_account_uid=other.uid, github_repository_id=saved.github_repository_id,
                github_repository="other/name", name="Other", description="")
        with self.assertRaises(ProjectRepoAccountNotFoundError):
            self.projects.create(repo_account_uid=uuid4(), github_repository_id=42,
                github_repository="owner/missing", name="Missing", description="")
        with self.assertRaises(ValueError), self.resources.transactions.transaction():
            self.resources.projects.add(Project(saved.uid, saved.repo_account_uid, 43, "owner/other", "collision", ""))
        self.assertEqual(self.projects.list(), (saved,))

    def test_repository_rejects_coerced_ids_and_changed_permanent_associations(self):
        saved = self.create_project()
        with self.resources.transactions.transaction(): native = self.resources.projects.get(saved.uid)
        for value in (True, 1.5, "1", 0, -1, 2**63):
            with self.subTest(value=value), self.assertRaises(ValueError), self.resources.transactions.transaction():
                self.resources.projects.add(replace(native, uid=uuid4(), github_repository_id=value))
        for fields in ({"repo_account_uid":uuid4()}, {"github_repository_id":100}, {"github_repository":"owner/changed"}):
            with self.subTest(fields=fields), self.assertRaises(ProjectAssociationError), self.resources.transactions.transaction():
                self.resources.projects.save(replace(native, name="Rejected", **fields))
        self.assertEqual(self.projects.get(saved.uid), saved)

    def test_native_uuid_and_named_constraints_match_alembic_metadata(self):
        with self.connection() as connection:
            inspector = inspect(connection)
            entities = {
                "repo_accounts", "repo_account_authorizations", "projects",
                "owners", "installation_security", "audit_events", "owner_sessions",
                "owner_authenticators", "owner_login_challenges", "owner_grants", "owner_operator_operations",
                "agents", "agent_runtimes", "machines", "runtime_machine_associations",
                "runtime_authentication_keys", "machine_certificates", "runtime_key_transitions",
                "enrollment_authorizations", "runtime_authentication_operations",
                "runtime_authentication_challenges", "runtime_sessions", "runtime_credential_retirements",
                "runtime_recovery_receipts", "runtime_integrations", "runtime_session_presence",
                "runtime_presence_challenges", "runtime_presence_admission", "runtime_observations",
                "capability_manifests", "capability_manifest_revisions", "capability_verifications",
            }
            self.assertEqual(set(inspector.get_table_names(schema="public")),
                             entities | {"alembic_version"})
            for table in sorted(entities):
                self.assertEqual(inspector.get_pk_constraint(table, schema="public")["constrained_columns"], ["uid"])
                uid = next(column for column in inspector.get_columns(table, schema="public") if column["name"] == "uid")
                self.assertEqual(str(uid["type"]), "UUID")
                self.assertIsNone(uid["default"])
            self.assertEqual(compare_metadata(MigrationContext.configure(connection, opts={"include_schemas":True}), Base.metadata), [])

    def test_binding_upsert_preserves_uid_and_unique_owner_and_reference(self):
        account = self.owner()
        binding = self.binding(account)
        with self.resources.transactions.transaction(): self.resources.bindings.save(binding)
        replacement = replace(binding, credential_key=str(uuid4()), authorized_at=100001.0)
        with self.resources.transactions.transaction(): self.resources.bindings.save(replacement)
        with self.resources.transactions.transaction(): self.assertEqual(self.resources.bindings.get(account.uid), replacement)
        with self.assertRaises(ValueError), self.resources.transactions.transaction():
            self.resources.bindings.save(replace(replacement, uid=uuid4()))
        other = self.owner(uid=uuid4(), github_id=20)
        with self.assertRaises(PersistenceError), self.resources.transactions.transaction():
            self.resources.bindings.save(replace(replacement, uid=uuid4(), repo_account_uid=other.uid))
        with self.resources.transactions.transaction(): self.assertEqual(self.resources.bindings.get(account.uid), replacement)

    def test_multi_repository_failure_rolls_back_account_binding_and_project(self):
        account = RepoAccount(uuid4(), 100, "fixture", "user")
        with self.assertRaises(RuntimeError):
            with self.resources.transactions.transaction():
                self.resources.accounts.add(account)
                self.resources.bindings.save(self.binding(account))
                self.projects.create(repo_account_uid=account.uid, github_repository_id=101,
                    github_repository="fixture/repo", name="Fixture", description="")
                raise RuntimeError("controlled failure after all three flushes")
        self.assertEqual(self.accounts.list(), ())
        self.assertEqual(self.projects.list(), ())
        with self.connection() as connection:
            self.assertEqual(connection.scalar(text("SELECT count(*) FROM repo_account_authorizations")), 0)

    def test_binding_reads_reject_invalid_stored_metadata(self):
        account = self.owner()
        binding = self.binding(account)
        for field, value in (("authorized_at",-1), ("authorized_at",float("nan")),
                             ("credential_key","not-a-key"), ("client_id","")):
            with self.subTest(field=field, value=value):
                with self.resources.transactions.transaction(): self.resources.bindings.save(binding)
                with self.connection() as connection:
                    connection.execute(text(f"UPDATE repo_account_authorizations SET {field}=:value"), {"value":value})
                with self.assertRaises(PersistenceError), self.resources.transactions.transaction():
                    self.resources.bindings.get(account.uid)

    def test_binding_missing_owner_remains_distinct_from_operational_failure(self):
        account = RepoAccount(uuid4(), 100, "missing", "user")
        with self.assertRaises(LookupError), self.resources.transactions.transaction():
            self.resources.bindings.save(self.binding(account))
        with self.connection() as connection:
            self.assertEqual(connection.scalar(text("SELECT count(*) FROM repo_account_authorizations")), 0)

    def test_nested_services_do_not_commit_before_outer_transaction(self):
        account = RepoAccount(uuid4(), 100, "fixture", "user")
        with self.resources.transactions.transaction():
            self.resources.accounts.add(account)
            project = self.projects.create(repo_account_uid=account.uid, github_repository_id=101,
                github_repository="fixture/repo", name="Fixture", description="")
            with self.database.open() as observer:
                with observer.transactions.transaction(read_only=True):
                    self.assertIsNone(observer.accounts.get(account.uid))
                    self.assertIsNone(observer.projects.get(project.uid))
        self.assertEqual(self.projects.get(project.uid), project)

    def test_caught_inner_failure_is_rollback_only_and_next_scope_is_fresh(self):
        with self.assertRaisesRegex(RuntimeError, "nested failure"):
            with self.resources.transactions.transaction():
                self.resources.accounts.add(RepoAccount(uuid4(), 100, "fixture", "user"))
                try:
                    with self.resources.transactions.transaction(): raise ValueError("controlled")
                except ValueError:
                    pass
        self.assertEqual(self.accounts.list(), ())
        self.assertEqual(self.database.engine.pool.checkedout(), 0)
        self.owner()
        self.assertEqual(len(self.accounts.list()), 1)

    def test_repository_cannot_autobegin_or_operate_without_application_scope(self):
        with self.assertRaisesRegex(RuntimeError, "explicit transaction"):
            self.resources.projects.list()
        with self.assertRaises(InvalidRequestError):
            self.resources.projects._session.execute(text("SELECT 1"))
        with Session(self.database.engine) as session:
            session.execute(text("SELECT 1"))
            with self.assertRaisesRegex(RuntimeError, "unmanaged"):
                with SessionTransactions(session).transaction(): pass
        self.assertEqual(self.database.engine.pool.checkedout(), 0)

    def test_readonly_scopes_reject_real_writes_and_nested_write_scopes(self):
        with self.assertRaises(PersistenceError), self.resources.transactions.transaction(read_only=True):
            self.resources.accounts.add(RepoAccount(uuid4(), 100, "fixture", "user"))
        with self.assertRaises(RuntimeError), self.resources.transactions.transaction(read_only=True):
            with self.resources.transactions.transaction(): pass
        self.assertEqual(self.accounts.list(), ())

    def test_manager_cannot_cross_threads_and_separate_scopes_release_connections(self):
        def misuse():
            with self.resources.transactions.transaction(): pass
        with ThreadPoolExecutor(max_workers=1) as pool:
            with self.assertRaisesRegex(RuntimeError, "cross workers"): pool.submit(misuse).result(timeout=5)
        for _ in range(3):
            self.assertEqual(self.projects.list(), ())
            self.assertEqual(self.database.engine.pool.checkedout(), 0)

    def test_concurrent_numeric_insert_has_one_winner_without_duplicate_retry(self):
        account = self.owner()
        barrier = threading.Barrier(2)
        def insert_one():
            with self.database.open() as resources:
                service = ProjectService(resources.projects, resources.transactions)
                barrier.wait(timeout=10)
                try:
                    return service.create(repo_account_uid=account.uid, github_repository_id=101,
                        github_repository="owner/repo", name="Concurrent", description="")
                except DuplicateRepositoryError:
                    return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: insert_one(), range(2)))
        self.assertEqual(sum(result is not None for result in results), 1)
        self.assertEqual(len(self.projects.list()), 1)
        self.assertEqual(self.database.engine.pool.checkedout(), 0)

    def test_concurrent_descriptive_updates_preserve_identity(self):
        project = self.create_project()
        barrier = threading.Barrier(2)
        def update_one(name):
            with self.database.open() as resources:
                service = ProjectService(resources.projects, resources.transactions)
                barrier.wait(timeout=10)
                return service.update(project.uid, ProjectUpdate(name=name, description=name))
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(update_one, ("First", "Second")))
        self.assertTrue(all(result.uid == project.uid and result.github_repository_id == project.github_repository_id for result in results))
        self.assertIn(self.projects.get(project.uid).name, ("First", "Second"))

    def test_refresh_claim_is_committed_visible_and_old_reference_cannot_finish_reconnect(self):
        account = self.owner()
        binding = self.binding(account)
        with self.resources.transactions.transaction(): self.resources.bindings.save(binding)
        with self.resources.transactions.transaction(): self.assertTrue(self.resources.bindings.claim_refresh(account.uid, binding.credential_key))
        with self.database.open() as observer:
            with observer.transactions.transaction():
                self.assertEqual(observer.bindings.get(account.uid).refresh_state, "refreshing")
                self.assertFalse(observer.bindings.claim_refresh(account.uid, binding.credential_key))
                replacement = replace(binding, credential_key=str(uuid4()))
                observer.bindings.save(replacement)
        with self.resources.transactions.transaction():
            self.assertFalse(self.resources.bindings.finish_refresh(account.uid, binding.credential_key, succeeded=True))
            self.assertEqual(self.resources.bindings.get(account.uid), replacement)

    def test_commit_acknowledgement_failure_is_uncertain_without_automatic_retry(self):
        owner = self.owner()
        original = self.database.engine.dialect.do_commit
        commits = []
        def lost_ack(connection):
            original(connection)
            commits.append(True)
            raise OperationalError("", {}, RuntimeError("controlled lost acknowledgement"))
        with patch.object(self.database.engine.dialect, "do_commit", lost_ack):
            with self.assertRaises(PersistenceError) as raised:
                self.projects.create(repo_account_uid=owner.uid, github_repository_id=101,
                    github_repository="owner/repo", name="Persisted", description="")
        self.assertTrue(raised.exception.outcome_unknown)
        self.assertEqual(commits, [True])
        self.assertEqual(len(self.projects.list()), 1)
        self.assertEqual(self.database.engine.pool.checkedout(), 0)

    def test_downgrade_and_reprovision_are_explicit_and_reproducible(self):
        with self.connection() as connection:
            config = Config(str(ROOT / "alembic.ini"))
            config.attributes["connection"] = connection
            command.downgrade(config, "base")
        with self.assertRaises(PersistenceError):
            with self.database.open(): pass
        self.migrate()
        self.assertEqual(self.projects.list(), ())

    def test_failed_migration_rolls_back_schema_and_revision_together(self):
        expected_revision = ScriptDirectory.from_config(Config(str(ROOT / "alembic.ini"))).get_current_head()
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "versions").mkdir()
            (root / "env.py").write_text((ROOT / "migrations/env.py").read_text())
            for revision in (ROOT / "migrations/versions").glob("*.py"):
                (root / "versions" / revision.name).write_text(revision.read_text())
            (root / "versions/failure.py").write_text('from alembic import op\nimport sqlalchemy as sa\nrevision="controlled_failure"\ndown_revision='+repr(expected_revision)+'\ndef upgrade():\n op.create_table("migration_witness", sa.Column("value",sa.Text()))\n raise RuntimeError("controlled migration failure")\ndef downgrade():\n pass\n')
            config = Config()
            config.set_main_option("script_location", str(root))
            with self.assertRaisesRegex(RuntimeError, "controlled migration failure"):
                with self.connection() as connection:
                    config.attributes["connection"] = connection
                    command.upgrade(config, "head")
        with self.connection() as connection:
            self.assertNotIn("migration_witness", inspect(connection).get_table_names())
            self.assertEqual(connection.scalar(text("SELECT version_num FROM alembic_version")), expected_revision)

    def test_two_competing_refresh_claims_have_exactly_one_winner(self):
        account = self.owner()
        binding = self.binding(account)
        with self.resources.transactions.transaction(): self.resources.bindings.save(binding)
        barrier = threading.Barrier(2)
        def claim():
            with self.database.open() as resources:
                barrier.wait(timeout=10)
                with resources.transactions.transaction():
                    return resources.bindings.claim_refresh(account.uid, binding.credential_key)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: claim(), range(2)))
        self.assertEqual(sorted(results), [False, True])

    def test_final_binding_lock_blocks_refresh_until_write_scope_finishes(self):
        account = self.owner()
        binding = self.binding(account)
        with self.resources.transactions.transaction(): self.resources.bindings.save(binding)
        started = threading.Event()
        pids = []
        def claim():
            with self.database.open() as resources:
                with resources.transactions.transaction():
                    pids.append(resources.bindings._session.scalar(text("SELECT pg_backend_pid()")))
                    started.set()
                    return resources.bindings.claim_refresh(account.uid, binding.credential_key)
        with ThreadPoolExecutor(max_workers=1) as pool:
            with self.resources.transactions.transaction():
                self.assertEqual(self.resources.bindings.get(account.uid), binding)
                future = pool.submit(claim)
                self.assertTrue(started.wait(timeout=5))
                deadline = time.monotonic() + 3
                blocked = False
                while time.monotonic() < deadline:
                    with self.connection() as connection:
                        blocked = connection.scalar(text("SELECT wait_event_type FROM pg_stat_activity WHERE pid=:pid"), {"pid":pids[0]}) == "Lock"
                    if blocked: break
                    time.sleep(0.01)
                self.assertTrue(blocked, "Competing refresh did not wait for the final binding row lock")
                self.assertFalse(future.done())
            self.assertTrue(future.result(timeout=5))
