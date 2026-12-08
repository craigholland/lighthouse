"""Exercise the real Message journal only against a disposable PostgreSQL 17."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from threading import Barrier, Event
from time import monotonic, sleep
from uuid import uuid4

from sqlalchemy import text

from src.backend.domain.errors.messaging import MessageConflictError
from src.backend.domain.message import Envelope, Message, MessageStatus, Participant, ParticipantKind
from tests.postgres_fixtures import PostgresTestCase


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
        from src.backend.domain.communication import DeliveryAttribution

        queued = self.envelope(self.role, "first")
        later = self.envelope(self.role, "later", accepted=self.at + timedelta(seconds=1))
        # Backdating creation must not overtake the earlier Node acceptance.
        later = replace(later, message=replace(later.message, created_datetime=self.at - timedelta(days=1)))
        other = self.envelope(self.other, "other")
        journal = self.resources.communications
        attempt = DeliveryAttribution(queued.message.uid, uuid4(), uuid4(), uuid4(), self.at, True)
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
        from src.backend.domain.communication import DeliveryAttribution, HandoffOutcome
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
            known = attempt.reported(HandoffOutcome.NOT_ACCEPTED, self.at)
            journal.save_delivery(replace(entry, attempts=(known,), diagnostic="NOT_ACCEPTED"))
            other = DeliveryAttribution(old.message.uid, uuid4(), uuid4(), uuid4(), self.at + timedelta(seconds=5),
                                        True, host_context_ref="test-context", offer_count=2)
            journal.save_delivery(replace(entry, attempts=(known, other)))
        with self.assertRaises(CommunicationDeniedError), self.resources.transactions.transaction():
            entry = journal.get(old.message.uid, for_update=True)
            journal.save_delivery(replace(entry, attempts=(other,)))
        with self.resources.transactions.transaction():
            entry = journal.get(old.message.uid, for_update=True)
            self.assertEqual(entry.attempts, (known, other))
            entry.envelope.mark_read(self.at + timedelta(seconds=6))
            journal.save_envelope(entry.envelope)
        with self.assertRaises(CommunicationDeniedError), self.resources.transactions.transaction():
            journal.save_delivery(replace(entry, attempts=(known, other)))
