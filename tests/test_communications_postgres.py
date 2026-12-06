"""Exercise the real Message journal only against a disposable PostgreSQL 17."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from threading import Barrier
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

    def test_role_specific_claim_and_retained_milestones(self):
        """Keep attempted work out of claims and history inside the caller's role."""
        from src.backend.domain.communication import DeliveryAttribution

        queued = self.envelope(self.role, "first")
        later = self.envelope(self.role, "later", accepted=self.at + timedelta(seconds=1))
        other = self.envelope(self.other, "other")
        journal = self.resources.communications
        attempt = DeliveryAttribution(queued.message.uid, uuid4(), uuid4(), uuid4(), self.at, True)
        with self.resources.transactions.transaction():
            for initial in (later, queued, other):
                journal.accept(initial, None)
            self.assertEqual(journal.next_unattempted(self.role).envelope, queued)
            journal.record_handoff(attempt)
        with self.resources.transactions.transaction():
            self.assertEqual(journal.next_unattempted(self.role).envelope, later)
            self.assertEqual(journal.next_unattempted(self.other).envelope, other)
            entry = journal.get(queued.message.uid, for_update=True)
            self.assertEqual(entry.attempts, (attempt,))
            entry.envelope.mark_read(self.at + timedelta(seconds=2))
            journal.save_envelope(entry.envelope)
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
