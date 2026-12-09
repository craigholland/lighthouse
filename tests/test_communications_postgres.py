"""Exercise the real Message journal only against a disposable PostgreSQL 17."""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from threading import Barrier, Event
from time import monotonic, sleep
from uuid import uuid4

from alembic import command
from alembic.config import Config
from psycopg import sql
from sqlalchemy import event, text
from sqlalchemy.orm import Session

from src.backend.domain.errors.messaging import MessageConflictError
from src.backend.domain.message import Envelope, Message, MessageStatus, Participant, ParticipantKind
from src.backend.infrastructure.database.repositories.communications_repository import CommunicationsRepository
from tests.postgres_fixtures import PostgresTestCase, ROOT


class JournalTests(PostgresTestCase):
    """Use one fresh migrated database per actual persistence check."""

    def setUp(self):
        """Create existing Project and two Backend-owned role definitions."""
        super().setUp()
        owner = self.owner()
        self.project, self.role, self.other = uuid4(), uuid4(), uuid4()
        with self.connection() as connection:
            connection.execute(text("""
                INSERT INTO projects (uid, repo_account_uid, github_repository_id, github_repository, name, description)
                VALUES (:project, :owner, 20, 'fixture/repo', 'Project', '')
            """), {"project": self.project, "owner": owner.uid})
            for role in (self.role, self.other):
                connection.execute(text("""
                    INSERT INTO project_roles (uid, project_uid, name, description, responsibilities, permissions)
                    VALUES (:role, :project, 'Test Role', '', '{}', '{"message.read"}')
                """), {"role": role, "project": self.project})
        self.at = datetime(2026, 12, 6, 19, tzinfo=UTC)

    def envelope(self, recipient, content, *, accepted=None):
        """Construct a native Owner message with a fixed UTC creation time."""
        value = Message(
            uuid4(), self.project, Participant(ParticipantKind.OWNER),
            Participant(ParticipantKind.PROJECT_ROLE, recipient), content, self.at,
        )
        return Envelope(value, MessageStatus.PENDING, accepted or self.at)

    def test_exact_uid_insert_is_atomic_under_concurrent_transactions(self):
        """Same message converges; a changed field never overwrites it."""
        original = self.envelope(self.role, "One Unicode message: 🌕")
        barrier = Barrier(2, timeout=8)

        def accept():
            """Run concurrent admission using a different actual Session."""
            with self.database.open() as scope, scope.transactions.transaction():
                barrier.wait()
                return scope.communications.accept(original, None)

        with ThreadPoolExecutor(max_workers=2) as executor:
            a = executor.submit(accept)
            b = executor.submit(accept)
            self.assertEqual(a.result(timeout=15), original)
            self.assertEqual(b.result(timeout=15), original)

        with self.assertRaises(MessageConflictError), self.resources.transactions.transaction():
            altered = Envelope(replace(original.message, content="changed"), MessageStatus.PENDING, self.at)
            self.resources.communications.accept(altered, None)
        with self.resources.transactions.transaction(read_only=True):
            self.assertEqual(self.resources.communications.get(original.message.uid).envelope, original)

    def test_real_commit_order_scoped_page_and_resume(self):
        """A waiting writer cannot publish past an uncommitted lower revision."""
        from src.backend.domain.errors.messaging import ConversationResetRequiredError

        early = self.envelope(self.role, "early")
        late = self.envelope(self.other, "late")
        inserted, release, entering = Event(), Event(), Event()

        def write_first():
            """Keep one committed-order allocation open until the test releases it."""
            with self.database.open() as scope, scope.transactions.transaction():
                scope.communications.serialize_changes()
                scope.communications.accept(early, None)
                inserted.set()
                if not release.wait(8):
                    raise AssertionError("Timed out holding the disposable writer")

        def write_second():
            """Allocate only after acquiring the same native transaction lock."""
            with self.database.open() as scope, scope.transactions.transaction():
                entering.set()
                scope.communications.serialize_changes()
                scope.communications.accept(late, None)

        with ThreadPoolExecutor(max_workers=2) as workers:
            first = workers.submit(write_first)
            try:
                self.assertTrue(inserted.wait(5))
                second = workers.submit(write_second)
                self.assertTrue(entering.wait(5))
                deadline = monotonic() + 4
                while monotonic() < deadline:
                    with self.connection() as conn:
                        waiting = conn.scalar(text("SELECT count(*) FROM pg_locks WHERE locktype='advisory' AND NOT granted AND database=(SELECT oid FROM pg_database WHERE datname=current_database())"))
                    if waiting:
                        break
                    sleep(.02)
                self.assertGreater(waiting, 0)
                journal = self.resources.communications
                with self.resources.transactions.transaction(read_only=True):
                    self.assertEqual(journal.changes(self.project, None, 0, 1).next_revision, 0)
                self.assertFalse(second.done())
            finally:
                release.set()
            first.result(timeout=8)
            second.result(timeout=8)

        with self.resources.transactions.transaction(read_only=True):
            first_page = journal.changes(self.project, None, 0, 1)
            self.assertTrue(first_page.has_more)
            self.assertEqual(first_page.changes[0].entry.envelope, early)
            tail = journal.changes(self.project, None, first_page.next_revision, 1)
            self.assertEqual(tail.changes[0].entry.envelope, late)
            self.assertGreater(tail.next_revision, first_page.next_revision)
            restricted = journal.changes(self.project, early.message.recipient, 0, 10)
            self.assertEqual(tuple(change.entry.envelope for change in restricted.changes), (early,))
            self.assertEqual(restricted.next_revision, tail.next_revision)
            with self.assertRaises(ConversationResetRequiredError):
                journal.changes(self.project, None, tail.next_revision + 1, 1)

    def test_role_specific_claim_and_retained_milestones(self):
        """Exercise production pending/handoff updates and retained role history."""
        from src.backend.domain.communication import DeliveryAttribution, DeliveryDisposition

        queued = self.envelope(self.role, "first")
        later = self.envelope(self.role, "later", accepted=self.at + timedelta(seconds=1))
        # Backdating creation must not overtake the earlier Node acceptance.
        later = replace(later, message=replace(later.message, created_datetime=self.at - timedelta(days=1)))
        other = self.envelope(self.other, "other")
        journal = self.resources.communications
        attempt = DeliveryAttribution(queued.message.uid, uuid4(), uuid4(), uuid4(), self.at, True,
                                      disposition=DeliveryDisposition.NEW_INPUT)
        with self.resources.transactions.transaction():
            journal.serialize_changes()
            for initial in (later, queued, other):
                journal.accept(initial, None)
            pending = journal.pending(self.role)
            self.assertEqual(tuple(entry.envelope for entry in pending), (queued, later))
            journal.save_delivery(replace(pending[0], attempts=(attempt,)))
        with self.resources.transactions.transaction():
            journal.serialize_changes()
            # Pending retains uncertain attempts for Service-owned retry policy.
            self.assertEqual(tuple(entry.envelope for entry in journal.pending(self.role)), (queued, later))
            self.assertEqual(journal.pending(self.other)[0].envelope, other)
            entry = journal.get(queued.message.uid, for_update=True)
            self.assertEqual(entry.attempts, (attempt,))
            entry.envelope.mark_read(self.at + timedelta(seconds=2))
            journal.save_envelope(entry.envelope)
            self.assertEqual(journal.pending(self.role)[0].envelope, later)
        with self.resources.transactions.transaction(read_only=True):
            candidate = journal.get(queued.message.uid)
            self.assertEqual(candidate.envelope.status, MessageStatus.READ)
            self.assertEqual(candidate.attempts, (attempt,))
            history = journal.conversation(self.project, queued.message.recipient, 2)
            self.assertEqual([row.envelope.message.uid for row in history], [queued.message.uid, later.message.uid])

    def test_delivery_jsonb_legacy_and_keyset_preserve_exact_attribution(self):
        """Round-trip the new update path with old-shaped rows and positive receipts."""
        from src.backend.domain.communication import DeliveryAttribution, DeliveryDisposition, HandoffOutcome
        from src.backend.domain.errors.messaging import CommunicationDeniedError

        old, new = (self.envelope(self.role, label) for label in ("old", "new"))
        journal = self.resources.communications
        attempt = DeliveryAttribution(old.message.uid, uuid4(), uuid4(), uuid4(), self.at, True)
        with self.resources.transactions.transaction():
            journal.accept(old, None)
            journal.accept(new, None)
        with self.connection() as connection:
            connection.execute(text("""
                UPDATE messages SET attempts = CAST(:attempt AS jsonb) WHERE uid = :uid
            """), {"uid": old.message.uid, "attempt": json.dumps([{
                "message_uid": str(attempt.message_uid), "runtime_uid": str(attempt.runtime_uid),
                "role_assignment_uid": str(attempt.role_assignment_uid), "correlation_uid": str(attempt.correlation_uid),
                "started_datetime": self.at.isoformat(), "acknowledgement_allowed": True,
            }])})
        with self.resources.transactions.transaction():
            first, = journal.pending(self.role, 1)
            second, = journal.pending(self.role, 1, after=(first.envelope.accepted_datetime, first.envelope.message.uid))
            self.assertEqual({first.envelope.message.uid, second.envelope.message.uid},
                             {old.message.uid, new.message.uid})
            entry = journal.get(old.message.uid, for_update=True)
            self.assertEqual(entry.attempts, (attempt,))
            self.assertEqual(attempt.outcome, HandoffOutcome.UNCERTAIN)
            self.assertIs(attempt.disposition, DeliveryDisposition.EVIDENCE_ONLY)
            known = attempt.reported(HandoffOutcome.NOT_ACCEPTED, self.at)
            journal.save_delivery(replace(entry, attempts=(known,), diagnostic="NOT_ACCEPTED"))
            self.assertFalse(known.refused_new_input)
        other = DeliveryAttribution(old.message.uid, uuid4(), uuid4(), uuid4(), self.at + timedelta(seconds=5),
                                    True, host_context_ref="test-context", offer_count=2,
                                    disposition=DeliveryDisposition.NEW_INPUT)
        with self.assertRaises(CommunicationDeniedError), self.resources.transactions.transaction():
            entry = journal.get(old.message.uid, for_update=True)
            journal.save_delivery(replace(entry, attempts=(known, other)))
        with self.assertRaises(CommunicationDeniedError), self.resources.transactions.transaction():
            entry = journal.get(old.message.uid, for_update=True)
            journal.save_delivery(replace(entry, attempts=(other,)))
        with self.resources.transactions.transaction():
            entry = journal.get(old.message.uid, for_update=True)
            self.assertEqual(entry.attempts, (known,))
            entry.envelope.mark_read(self.at + timedelta(seconds=6))
            journal.save_envelope(entry.envelope)
        with self.assertRaises(CommunicationDeniedError), self.resources.transactions.transaction():
            journal.save_delivery(replace(entry, attempts=(known,)))

    def test_pending_index_migration_preserves_journal_and_keyset(self):
        """Rebuild on retained data and observe the real bound, warmed claim query."""
        from src.backend.domain.communication import DeliveryAttribution, DeliveryDisposition

        old_head, new_head = "20261207_02", "20261208_01"
        index_name = "ix_messages_pending_role"

        def downgrade():
            with self.connection() as connection:
                config = Config(str(ROOT / "alembic.ini"))
                config.attributes["connection"] = connection
                command.downgrade(config, old_head)

        def assert_index(head, *, old):
            with self.connection() as connection:
                self.assertEqual(connection.scalar(text("SELECT version_num FROM alembic_version")), head)
                keys, predicate, method, valid, unique = connection.execute(text("""
                    SELECT ARRAY(SELECT pg_get_indexdef(i.indexrelid, n, false)
                                 FROM generate_series(1, i.indnkeyatts) AS n),
                           pg_get_expr(i.indpred, i.indrelid), am.amname, i.indisvalid, i.indisunique
                    FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid
                    JOIN pg_am am ON am.oid = c.relam
                    WHERE c.oid = 'public.ix_messages_pending_role'::regclass
                      AND i.indrelid = 'public.messages'::regclass
                """)).one()
            self.assertEqual(keys, ["recipient_role_uid", "accepted_datetime", "uid"])
            self.assertEqual((method, valid, unique), ("btree", True, False))
            expected = "((status = 'PENDING'::text) AND (attempts = '[]'::jsonb))" if old else "(status = 'PENDING'::text)"
            self.assertEqual(predicate, expected)

        queued = sorted((self.envelope(self.role, str(i)) for i in range(3)), key=lambda row: row.message.uid)
        read = self.envelope(self.role, "retained READ")
        other = self.envelope(self.other, "other role")
        attempt = DeliveryAttribution(queued[1].message.uid, uuid4(), uuid4(), uuid4(), self.at, True,
                                      disposition=DeliveryDisposition.NEW_INPUT)
        focus = [row.message.uid for row in (*queued, read, other)]

        def snapshot():
            with self.connection() as connection:
                messages = connection.execute(text("""
                    SELECT to_jsonb(m) FROM messages m WHERE uid = ANY(:focus) ORDER BY uid
                """), {"focus": focus}).scalars().all()
                grants = connection.execute(text("""
                    SELECT c.relname, c.relacl::text, a.attname, a.attacl::text
                    FROM pg_class c LEFT JOIN pg_attribute a
                      ON a.attrelid = c.oid AND a.attacl IS NOT NULL
                    WHERE c.oid IN ('public.messages'::regclass, 'public.message_change_revision_seq'::regclass)
                    ORDER BY c.relname, a.attname
                """)).all()
                node_exists = connection.scalar(text("SELECT to_regrole('lighthouse_node') IS NOT NULL"))
                if node_exists:
                    self.assertIn("lighthouse_node", str(grants))
                return messages, grants

        def check_queue_and_plan():
            with self.connection() as connection, Session(bind=connection) as session, session.begin():
                principal = "fixture admin"
                if connection.scalar(text("SELECT to_regrole('lighthouse_node') IS NOT NULL")):
                    connection.exec_driver_sql("SET LOCAL ROLE lighthouse_node")
                    principal = connection.scalar(text("SELECT current_user"))
                repository = CommunicationsRepository(session)
                first, = repository.pending(self.role, 1)
                key = (first.envelope.accepted_datetime, first.envelope.message.uid)
                seen = []

                def capture(_conn, _cursor, statement, params, _context, _many):
                    seen.append((statement, params))

                event.listen(connection, "before_cursor_execute", capture)
                try:
                    for _ in range(16):
                        second, = repository.pending(self.role, 1, after=key)
                finally:
                    event.remove(connection, "before_cursor_execute", capture)
                self.assertEqual(len(seen), 16)
                statement, params = seen[-1]
                self.assertIn("FOR UPDATE", statement)
                third, = repository.pending(self.role, 1, after=(
                    second.envelope.accepted_datetime, second.envelope.message.uid))
                self.assertEqual([first.envelope, second.envelope, third.envelope], queued)
                self.assertEqual(second.attempts, (attempt,))
                self.assertEqual(repository.pending(self.role, 1, after=(
                    third.envelope.accepted_datetime, third.envelope.message.uid)), ())
                self.assertEqual(tuple(entry.envelope for entry in repository.pending(self.other, 1)), (other,))
                # Match the driver's prepared statement, not a recompiled literal query.
                names = list(dict.fromkeys(re.findall(r"%\(([^)]+)\)s", statement)))
                server_sql = re.sub(r"%\(([^)]+)\)s", lambda m: f"${names.index(m[1]) + 1}", statement)
                raw = connection.connection.driver_connection
                with raw.cursor() as cursor:
                    cursor.execute("""
                        SELECT name, generic_plans, custom_plans FROM pg_prepared_statements WHERE statement = %s
                    """, (server_sql,))
                    prepared = cursor.fetchone()
                    if prepared:
                        name, generic, custom = prepared
                        cursor.execute(sql.SQL("EXPLAIN (FORMAT JSON) EXECUTE {} ({})").format(
                            sql.Identifier(name), sql.SQL(", ").join(sql.Literal(params[key]) for key in names)))
                    else:
                        generic = custom = 0
                        cursor.execute("EXPLAIN (FORMAT JSON) " + statement, params)
                    plan = cursor.fetchone()[0][0]["Plan"]

                def indexes(node):
                    found = {node["Index Name"]} if "Index Name" in node else set()
                    return found.union(*(indexes(child) for child in node.get("Plans", ())))

                return principal, generic, custom, indexes(plan)

        downgrade()
        assert_index(old_head, old=True)
        journal = self.resources.communications
        with self.resources.transactions.transaction():
            journal.serialize_changes()
            for row in reversed((*queued, read, other)):
                journal.accept(row, None)
            journal.save_delivery(replace(journal.get(queued[1].message.uid, for_update=True), attempts=(attempt,)))
            read.mark_read(self.at + timedelta(seconds=1))
            journal.save_envelope(read)
        with self.connection() as connection:
            connection.execute(text("""
                INSERT INTO messages
                    (uid, project_uid, recipient_role_uid, content, created_datetime, accepted_datetime,
                     status, delivered_datetime, read_datetime, attempts, diagnostic)
                SELECT gen_random_uuid(), :project, :other, 'fixture filler',
                       :later, :later, CASE WHEN n <= 4800 THEN 'READ' ELSE 'PENDING' END,
                       CASE WHEN n <= 4800 THEN CAST(:later AS timestamptz) END,
                       CASE WHEN n <= 4800 THEN CAST(:later AS timestamptz) END, '[]'::jsonb, ''
                FROM generate_series(1, 5000) AS n
            """), {"project": self.project, "other": self.other, "later": self.at + timedelta(minutes=1)})
            connection.exec_driver_sql("ANALYZE public.messages")
        baseline = snapshot()
        old_plan = check_queue_and_plan()
        self.assertNotIn(index_name, old_plan[3])

        self.migrate(new_head)
        assert_index(new_head, old=False)
        self.assertEqual(snapshot(), baseline)
        new_plan = check_queue_and_plan()
        print(f"AR03 default warmed keyset: old={old_plan!r}, new={new_plan!r}", flush=True)
        downgrade()
        assert_index(old_head, old=True)
        self.assertEqual(snapshot(), baseline)
        self.migrate(new_head)
        assert_index(new_head, old=False)
        self.assertEqual(snapshot(), baseline)
        final_plan = check_queue_and_plan()
        print(f"AR03 re-upgrade warmed keyset: {final_plan!r}", flush=True)
