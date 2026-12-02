"""Actual disposable PostgreSQL checks for the Owner storage boundary."""

import os
import unittest
from datetime import timedelta
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError

from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.owner_audit import (
    AuditActor, AuditEntry, AuditEventKind, AuditOutcome, AuditReason, AuditTarget,
)
from src.backend.domain.owner_security import SecurityMode
from src.backend.domain.repo_account import RepoAccount
from src.backend.infrastructure.database.sqlalchemy.session import Database
from tests.postgres_fixtures import ROOT, PostgresTestCase


@unittest.skipUnless(
    os.environ.get("LIGHTHOUSE_TEST_OWNER_RUNTIME") == "1",
    "Owner SQL role checks require the explicitly provisioned disposable cluster",
)
class OwnerPostgresTests(PostgresTestCase):
    def setUp(self):
        super().setUp()
        url = make_url(self.url).set(username="lighthouse_runtime")
        self.runtime = Database(url)
        self.addCleanup(self.runtime.dispose)
        self.owner_uid, self.installation_uid = uuid4(), uuid4()
        with self.runtime.engine.begin() as connection:
            self.assertEqual(connection.scalar(text("SELECT current_user")), "lighthouse_runtime")
            self.assertFalse(connection.scalar(text(
                "SELECT rolsuper FROM pg_catalog.pg_roles WHERE rolname = current_user"
            )))
            connection.execute(
                text("INSERT INTO public.owners (uid) VALUES (:uid)"), {"uid": self.owner_uid},
            )
            connection.execute(text("""
                INSERT INTO public.installation_security (uid, owner_uid, authority_epoch, mode)
                VALUES (:installation, :owner, 1, 'bootstrap_pending')
            """), {"installation": self.installation_uid, "owner": self.owner_uid})

    def test_guard_uses_measured_database_and_fences_concurrent_transition(self):
        with self.runtime.open() as graph, graph.transactions.transaction():
            installed = graph.owner_security.read(lock_for_admission=True)
            self.assertEqual(installed.mode, SecurityMode.BOOTSTRAP_PENDING)
            self.assertEqual((installed.installation_uid, installed.owner_uid),
                             (self.installation_uid, self.owner_uid))
            self.assertGreater(installed.database.system_identifier, 0)
            with self.assertRaises(DBAPIError) as held, self.runtime.engine.begin() as other:
                other.execute(text("SET LOCAL lock_timeout = '100ms'"))
                other.execute(text("UPDATE public.installation_security SET mode = 'ready'"))
            self.assertEqual(held.exception.orig.sqlstate, "55P03")
        with self.runtime.engine.begin() as other:
            other.execute(text("UPDATE public.installation_security SET mode = 'ready'"))
            actual_oid = other.scalar(text("""
                SELECT oid::bigint FROM pg_catalog.pg_database WHERE datname = current_database()
            """))
        with self.runtime.open() as graph, graph.transactions.transaction(read_only=True):
            installed = graph.owner_security.read()
            self.assertEqual(installed.mode, SecurityMode.READY)
            self.assertEqual(installed.database.database_oid, actual_oid)

    def test_runtime_cannot_add_second_owner_or_mutate_owner_uid(self):
        for sql, state in (
            ("INSERT INTO public.owners (uid) VALUES (:uid)", "23505"),
            ("INSERT INTO public.owners (uid, singleton) VALUES (:uid, false)", "23514"),
            ("UPDATE public.owners SET uid = :uid", "42501"),
            ("UPDATE public.installation_security SET owner_uid = :uid", "42501"),
            ("DELETE FROM public.owners", "42501"),
        ):
            with self.subTest(sql=sql), self.assertRaises(DBAPIError) as rejected:
                with self.runtime.engine.begin() as connection:
                    connection.execute(text(sql), {"uid": uuid4()})
            self.assertEqual(rejected.exception.orig.sqlstate, state)

    def test_runtime_audit_is_append_only_and_failure_rolls_back_state(self):
        event = AuditEntry(
            uuid4(), AuditEventKind.BOOTSTRAP, AuditActor.OPERATOR, None,
            AuditTarget.INSTALLATION, self.installation_uid, None, uuid4(),
            AuditOutcome.ADMITTED, AuditReason.ADMITTED,
        )
        account_uid = uuid4()
        with self.runtime.open() as graph:
            with graph.transactions.transaction():
                inserted = graph.owner_audit.append(event)
                self.assertEqual(inserted.entry, event)
                self.assertEqual(inserted.occurred_at.utcoffset(), timedelta(0))
            with self.assertRaises(PersistenceError), graph.transactions.transaction():
                graph.accounts.add(RepoAccount(account_uid, 101, "fixture", "user", ""))
                graph.owner_audit.append(event)
            with graph.transactions.transaction(read_only=True):
                self.assertEqual(graph.owner_security.read().mode, SecurityMode.BOOTSTRAP_PENDING)
        with self.runtime.engine.begin() as connection:
            self.assertEqual(connection.scalar(text("SELECT count(*) FROM public.audit_events")), 1)
            self.assertEqual(connection.scalar(text("SELECT count(*) FROM public.repo_accounts")), 0)
        for sql in (
            "UPDATE public.audit_events SET reason = 'anything'",
            "DELETE FROM public.audit_events",
            "TRUNCATE public.audit_events",
            "ALTER TABLE public.audit_events ADD COLUMN extra text",
            "CREATE TABLE public.owner_no_runtime_ddl (id int)",
        ):
            with self.subTest(sql=sql), self.assertRaises(DBAPIError) as rejected:
                with self.runtime.engine.begin() as connection:
                    connection.execute(text(sql))
            self.assertEqual(rejected.exception.orig.sqlstate, "42501")



class OwnerUpgradeTests(PostgresTestCase):
    def test_populated_baseline_upgrades_without_creating_an_owner(self):
        account_uid, project_uid = uuid4(), uuid4()
        with self.connection() as connection:
            config = Config(str(ROOT / "alembic.ini"))
            config.attributes["connection"] = connection
            command.downgrade(config, "20261130_02")
            connection.execute(text("""
                INSERT INTO public.repo_accounts (uid, github_id, login, account_type, label)
                VALUES (:uid, 5501, 'fixture', 'user', 'keep')
            """), {"uid": account_uid})
            connection.execute(text("""
                INSERT INTO public.projects
                    (uid, repo_account_uid, github_repository_id, github_repository, name, description)
                VALUES (:uid, :account, 5502, 'fixture/legacy', 'keep', 'still here')
            """), {"uid": project_uid, "account": account_uid})
            command.upgrade(config, "head")
            account = connection.execute(text(
                "SELECT uid, github_id, login, account_type, label FROM public.repo_accounts"
            )).one()
            project = connection.execute(text("""
                SELECT uid, repo_account_uid, github_repository_id, github_repository,
                       name, description FROM public.projects
            """)).one()
            self.assertEqual(tuple(account), (account_uid, 5501, "fixture", "user", "keep"))
            self.assertEqual(tuple(project), (
                project_uid, account_uid, 5502, "fixture/legacy", "keep", "still here",
            ))
            for table in ("owners", "installation_security", "audit_events"):
                self.assertEqual(connection.scalar(text(f"SELECT count(*) FROM public.{table}")), 0)
