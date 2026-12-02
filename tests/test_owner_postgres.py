"""Actual disposable PostgreSQL checks for the Owner storage boundary."""

import base64
import json
import os
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError

from src.backend.domain.errors.owner_security import OwnerAuthorizationError, OwnerHeldOperationError
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.owner_audit import (
    AuditActor, AuditEntry, AuditEventKind, AuditOutcome, AuditReason, AuditTarget,
)
from src.backend.domain.owner_grant import OwnerOperation
from src.backend.domain.owner_security import ReadyOwnerControl, SecurityMode
from src.backend.domain.owner_session import OwnerSession
from src.backend.domain.repo_account import RepoAccount
from src.backend.infrastructure.database.sqlalchemy.session import Database
from src.backend.infrastructure.adapters.owner_webauthn import OwnerWebAuthn
from src.backend.services.owner_fresh_verification import OwnerFreshVerification
from src.backend.services.owner_login import OwnerLogin
from src.backend.services.owner_session_authority import OwnerSessionAuthority, digest_owner_bearer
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

    def test_session_replacement_and_idle_touch_under_actual_runtime_role(self):
        first_verifier, second_verifier = bytes([1] * 32), bytes([2] * 32)
        with self.runtime.open() as graph:
            with graph.transactions.transaction():
                guard = graph.owner_security.read_for_transition()
                now = graph.owner_sessions.now()
                first = OwnerSession(uuid4(), guard.owner_uid, guard.authority_epoch, now, now)
                graph.owner_sessions.replace(first, first_verifier)
            with graph.transactions.transaction():
                guard = graph.owner_security.read_for_transition()
                now = graph.owner_sessions.now()
                second = OwnerSession(uuid4(), guard.owner_uid, guard.authority_epoch, now, now)
                graph.owner_sessions.replace(second, second_verifier)
            with graph.transactions.transaction(read_only=True):
                old = graph.owner_sessions.by_verifier(first_verifier)
                current = graph.owner_sessions.by_verifier(second_verifier)
                self.assertEqual(old.revoked_at, second.created_at)
                self.assertEqual(current, second)
            with graph.transactions.transaction():
                self.assertIsNotNone(graph.owner_security.read(lock_for_admission=True))
                found = graph.owner_sessions.by_verifier(second_verifier, lock=True)
                now = graph.owner_sessions.now()
                self.assertTrue(found.is_current(
                    now, owner_uid=guard.owner_uid, authority_epoch=guard.authority_epoch,
                ))
                graph.owner_sessions.touch(found.uid, now)
            with graph.transactions.transaction(read_only=True):
                updated = graph.owner_sessions.by_verifier(second_verifier)
                self.assertEqual(updated.created_at, second.created_at)
                self.assertEqual(updated.last_activity_at, now)
            with self.assertRaises(DBAPIError) as rejected, self.runtime.engine.begin() as connection:
                connection.execute(text("UPDATE public.owner_sessions SET verifier = verifier"))
            self.assertEqual(rejected.exception.orig.sqlstate, "42501")

    def test_session_authority_read_keepalive_and_audited_logout(self):
        bearer = base64.urlsafe_b64encode(bytes(range(32))).decode("ascii").rstrip("=")
        with self.runtime.engine.begin() as connection:
            connection.execute(text("UPDATE public.installation_security SET mode = 'ready'"))
        with self.runtime.open() as graph:
            with graph.transactions.transaction():
                guard = graph.owner_security.read_for_transition()
                now = graph.owner_sessions.now()
                session = OwnerSession(uuid4(), guard.owner_uid, guard.authority_epoch, now, now)
                graph.owner_sessions.replace(session, digest_owner_bearer(bearer))
            class Control:
                def read_ready(inner):
                    self.assertEqual(self.runtime.engine.pool.checkedout(), 0)
                    return ReadyOwnerControl(
                        guard.installation_uid, guard.owner_uid, guard.authority_epoch, guard.database,
                    )
            authority = OwnerSessionAuthority(
                Control(), graph.owner_security, graph.owner_sessions, graph.owner_audit,
                graph.transactions,
            )
            principal = authority.authenticate(bearer)
            self.assertEqual((principal.owner_uid, principal.session_uid), (guard.owner_uid, session.uid))
            with graph.transactions.transaction(read_only=True):
                self.assertEqual(graph.owner_sessions.by_verifier(digest_owner_bearer(bearer)), session)
            authority.keep_alive(bearer)
            with graph.transactions.transaction(read_only=True):
                extended = graph.owner_sessions.by_verifier(digest_owner_bearer(bearer))
                self.assertGreater(extended.last_activity_at, session.last_activity_at)
                self.assertEqual(extended.created_at, session.created_at)
            operation = uuid4()
            authority.logout(bearer, operation)
            with self.assertRaises(OwnerAuthorizationError):
                authority.authenticate(bearer)
            with self.runtime.engine.begin() as connection:
                logged = connection.execute(text("""
                    SELECT kind, actor_uid, session_uid, operation_uid FROM public.audit_events
                """)).one()
                self.assertEqual(tuple(logged), ("logout", guard.owner_uid, session.uid, operation))

    def test_actual_signature_consumption_and_session_issue(self):
        from tests import test_owner_webauthn as synthetic

        fixture = synthetic.OwnerWebAuthnTests()
        fixture.setUp()
        fixture.uid = self.owner_uid
        credential = fixture.register()
        with self.runtime.engine.begin() as connection:
            connection.execute(text("UPDATE public.installation_security SET mode = 'ready'"))
        with self.connection() as operator:
            operator.execute(text("""
                INSERT INTO public.owner_authenticators
                    (uid, owner_uid, credential_id, public_key, sign_count)
                VALUES (:uid, :owner, :id, :key, :count)
            """), {"uid": uuid4(), "owner": self.owner_uid, "id": credential.credential_id,
                    "key": credential.public_key, "count": credential.sign_count})
        with self.runtime.open() as graph:
            with graph.transactions.transaction(read_only=True):
                guard = graph.owner_security.read()

            class Control:
                def read_ready(inner):
                    self.assertEqual(self.runtime.engine.pool.checkedout(), 0)
                    return ReadyOwnerControl(
                        guard.installation_uid, guard.owner_uid, guard.authority_epoch, guard.database,
                    )

            class MeasuredVerifier(OwnerWebAuthn):
                def verify_assertion(inner, *args):
                    self.assertEqual(self.runtime.engine.pool.checkedout(), 0)
                    return super().verify_assertion(*args)

            login = OwnerLogin(
                Control(), graph.owner_security, graph.owner_sessions, graph.owner_ceremonies,
                MeasuredVerifier(), graph.owner_audit, graph.transactions,
            )
            bad = login.begin()
            fixture.challenge = base64.urlsafe_b64decode(json.loads(bad.options_json)["challenge"] + "=")
            with self.assertRaises(OwnerAuthorizationError):
                login.finish(bad.challenge_uid, fixture.id, fixture.assertion(flags=1))
            with self.assertRaises(OwnerAuthorizationError):
                login.finish(bad.challenge_uid, fixture.id, fixture.assertion())

            good = login.begin()
            fixture.challenge = base64.urlsafe_b64decode(json.loads(good.options_json)["challenge"] + "=")
            signed = fixture.assertion(handle=synthetic._encoded(self.owner_uid.bytes))
            issued = login.finish(good.challenge_uid, fixture.id, signed)
            with self.assertRaises(OwnerAuthorizationError):
                login.finish(good.challenge_uid, fixture.id, signed)
            with graph.transactions.transaction(read_only=True):
                self.assertEqual(
                    graph.owner_sessions.by_verifier(digest_owner_bearer(issued.bearer)).uid,
                    issued.session_uid,
                )
                self.assertIsNotNone(graph.owner_ceremonies.challenge(good.challenge_uid).consumed_at)
                self.assertEqual(graph.owner_ceremonies.credential(self.owner_uid, fixture.id).sign_count, 1)
        with self.runtime.engine.begin() as connection:
            results = connection.execute(text("""
                SELECT kind, outcome, actor FROM public.audit_events ORDER BY occurred_at
            """)).all()
            self.assertEqual([tuple(row) for row in results], [
                ("login", "denied", "unverified"),
                ("challenge_consumed", "succeeded", "owner"),
                ("login", "succeeded", "owner"),
            ])

        account_uid = uuid4()
        with self.runtime.open() as graph:
            authority = OwnerSessionAuthority(
                Control(), graph.owner_security, graph.owner_sessions, graph.owner_audit,
                graph.transactions,
            )
            grants = OwnerFreshVerification(
                authority, graph.owner_sessions, graph.owner_grants, graph.owner_ceremonies,
                MeasuredVerifier(), graph.owner_audit, graph.transactions,
            )
            operation = OwnerOperation.from_request(uuid4(), "POST", "/api/projects", b'{"test": 1}')
            with self.assertRaises(OwnerAuthorizationError):
                grants.claim(issued.bearer, operation)
            options = json.loads(grants.begin(issued.bearer, operation))
            fixture.challenge = base64.urlsafe_b64decode(options["challenge"] + "=")
            proof = fixture.assertion(count=2)
            with self.assertRaises(OwnerAuthorizationError):
                grants.finish(issued.bearer, replace(operation, method="DELETE"), fixture.id, proof)
            grants.finish(issued.bearer, operation, fixture.id, proof)
            with self.assertRaises(OwnerAuthorizationError):
                grants.claim(issued.bearer, OwnerOperation.from_request(
                    operation.uid, "POST", "/api/projects", b'{"test":1}',
                ))
            receipt = grants.claim(issued.bearer, operation)
            with self.assertRaises(OwnerHeldOperationError):
                grants.claim(issued.bearer, operation)
            control = authority.read_control()
            digest = digest_owner_bearer(issued.bearer)
            with self.assertRaisesRegex(RuntimeError, "rollback"), graph.transactions.transaction():
                grants.require_claim_in_scope(control, digest, receipt)
                graph.accounts.add(RepoAccount(account_uid, 101, "fixture", "user", ""))
                grants.complete_in_scope(
                    receipt, AuditEventKind.REPO_ACCOUNT_SAVE, AuditTarget.REPO_ACCOUNT,
                    account_uid, AuditOutcome.SUCCEEDED, AuditReason.COMPLETED,
                )
                raise RuntimeError("rollback")
            with graph.transactions.transaction(read_only=True):
                self.assertIsNone(graph.owner_grants.get_by_operation(operation.uid).outcome)
                self.assertIsNone(graph.accounts.get(account_uid))
            authority.logout(issued.bearer, uuid4())
            control = authority.read_control()
            with self.assertRaises(OwnerAuthorizationError), graph.transactions.transaction():
                grants.require_claim_in_scope(control, digest, receipt)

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
            for table in ("owners", "installation_security", "audit_events", "owner_sessions", "owner_grants", "owner_authenticators", "owner_login_challenges"):
                self.assertEqual(connection.scalar(text(f"SELECT count(*) FROM public.{table}")), 0)



class OwnerSessionTests(unittest.TestCase):
    def test_absolute_idle_epoch_and_revocation_boundaries(self):
        owner_uid = uuid4()
        created = datetime(2026, 1, 1, tzinfo=UTC)
        session = OwnerSession(uuid4(), owner_uid, 4, created, created)
        def allows(candidate, now, *, epoch=4):
            return candidate.is_current(now, owner_uid=owner_uid, authority_epoch=epoch)
        self.assertTrue(allows(session, created + timedelta(minutes=14, seconds=59)))
        self.assertFalse(allows(session, created + timedelta(minutes=15)))
        self.assertFalse(allows(session, created, epoch=3))
        self.assertFalse(allows(session, created - timedelta(seconds=1)))
        late = OwnerSession(session.uid, owner_uid, 4, created, created + timedelta(hours=7, minutes=59))
        self.assertFalse(allows(late, created + timedelta(hours=8)))
        revoked = OwnerSession(session.uid, owner_uid, 4, created, created, created)
        self.assertFalse(allows(revoked, created))
