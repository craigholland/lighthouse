"""Check scoped replay/projection and notification sequencing, not SQL commit order."""

from copy import deepcopy
from datetime import timedelta
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from src.backend.domain.communication import JournalChange, JournalPage, ReceiptMilestone
from src.backend.domain.errors.messaging import ConversationResetRequiredError, DeliveryUnavailableError
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.message import MessageStatus, Participant, ParticipantKind
from src.backend.domain.role_assignment import RoleAssignment
from src.backend.services.models.communications import ReceiptInput
import tests.test_communications as fixtures


class ConversationChangesTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.CommunicationTests()
        self.f.setUp()
        self.revisions = {}
        self.f.journal.changes = self.changes

    def changed(self, message):
        self.revisions[message.uid] = max(self.revisions.values(), default=0) + 1

    def changes(self, project_uid, participant, after, limit):
        self.assertEqual(self.f.storage.depth, 1)
        high = max(self.revisions.values(), default=0)
        if after > high:
            raise ConversationResetRequiredError()
        visible = sorted((revision, uid) for uid, revision in self.revisions.items()
                         if revision > after and self.f.journal.entries[uid].envelope.message.project_uid == project_uid
                         and (participant is None or participant in (
                             self.f.journal.entries[uid].envelope.message.sender,
                             self.f.journal.entries[uid].envelope.message.recipient)))
        selected = visible[:limit]
        more = len(visible) > limit
        return JournalPage(tuple(JournalChange(rev, deepcopy(self.f.journal.entries[uid])) for rev, uid in selected),
                           selected[-1][0] if more else high, more)

    def submit(self, **fields):
        message = self.f.prepare(**fields)
        self.f.messaging.submit_message(message, owner=self.f.owner)
        self.changed(message)
        return message

    def test_paged_replay_recovers_missed_late_read_without_regressing_evidence(self):
        f = self.f
        first = self.submit()
        f.now += timedelta(microseconds=1)
        second = self.submit(content="Second input")
        page = f.conversations.owner_changes(f.storage.project.uid, owner=f.owner, limit=1)
        self.assertTrue(page.has_more)
        self.assertEqual(page.entries[0].envelope.message.uid, first.uid)
        next_page = f.conversations.owner_changes(f.storage.project.uid, owner=f.owner, cursor=page.next_cursor, limit=1)
        self.assertFalse(next_page.has_more)
        self.assertEqual(next_page.entries[0].envelope.message.uid, second.uid)
        offer = f.delivery.take_next(token="a")
        f.now += timedelta(seconds=1)
        receipt = ReceiptInput(message_uid=first.uid, correlation_uid=offer.correlation_uid, milestone=ReceiptMilestone.READ)
        f.messaging.acknowledge(receipt, token="a")
        self.changed(first)
        # Simulate missed notifications and Project inactivity; query itself is not READ evidence.
        f.storage.project = f.storage.project.deactivate()
        recovered = f.conversations.owner_changes(f.storage.project.uid, owner=f.owner, cursor=next_page.next_cursor)
        self.assertEqual([e.envelope.message.uid for e in recovered.entries], [first.uid])
        evidence = recovered.entries[0].envelope
        self.assertEqual(evidence.status, MessageStatus.READ)
        f.now += timedelta(seconds=1)
        f.messaging.acknowledge(receipt.model_copy(update={"milestone": ReceiptMilestone.DELIVERED}), token="a")
        self.assertEqual(f.journal.entries[first.uid].envelope.read_datetime, evidence.read_datetime)
        self.assertEqual(f.journal.entries[second.uid].envelope.status, MessageStatus.PENDING)

    def test_role_projection_is_private_and_changed_assignment_requires_replay(self):
        f = self.f
        own = self.submit()
        other = self.submit(recipient=Participant(ParticipantKind.PROJECT_ROLE, f.role_b.uid))
        f.delivery.take_next(token="a")
        self.changed(own)
        page = f.conversations.runtime_changes(f.storage.project.uid, token="a")
        self.assertEqual([e.message.uid for e in page.messages], [own.uid])
        payload = page.model_dump_json()
        for hidden in (f.runtime_a.uid, f.runtime_b.uid, f.assignment_a.uid, f.assignment_b.uid):
            self.assertNotIn(str(hidden), payload)
        f.storage.assignments[f.assignment_a.uid] = f.assignment_a.release(f.now)
        f.storage.assignments[f.assignment_b.uid] = f.assignment_b.release(f.now)
        new = RoleAssignment(uuid4(), f.role_b.uid, f.runtime_a.uid, f.now)
        f.storage.assignments[new.uid] = new
        with self.assertRaises(ConversationResetRequiredError):
            f.conversations.runtime_changes(f.storage.project.uid, token="a", cursor=page.next_cursor)
        replay = f.conversations.runtime_changes(f.storage.project.uid, token="a")
        self.assertEqual([e.message.uid for e in replay.messages], [other.uid])

    def test_notifications_follow_commit_and_waits_hold_no_transaction(self):
        f = self.f
        published = []

        def publish(project_uid):
            self.assertEqual(f.storage.depth, 0)
            published.append(project_uid)

        def wait(project_uid, timeout):
            self.assertEqual(f.storage.depth, 0)
            raise DeliveryUnavailableError()

        wakeups = SimpleNamespace(publish=publish, wait=wait)
        f.messaging._wakeups = wakeups
        self.submit()
        self.assertEqual(published, [f.storage.project.uid])
        message = f.prepare(content="Failed commit")
        f.commit_fails = True
        with self.assertRaises(PersistenceError):
            f.messaging.submit_message(message, owner=f.owner)
        self.assertEqual(len(published), 1)
        f.conversations._wakeups = wakeups
        with patch('src.backend.services.lighthouse_node.conversation_service.sleep') as sleep:
            f.conversations.wait_for_changes(f.storage.project.uid, timeout_seconds=1)
        sleep.assert_called_once_with(1)

    def test_journal_serialization_precedes_receipt_row_lock(self):
        f = self.f
        message = self.submit()
        offer = f.delivery.take_next(token="a")
        original_get = f.journal.get
        order = []
        f.journal.serialize_changes = lambda: order.append("serialize")

        def get(uid, *, for_update=False):
            if for_update:
                self.assertEqual(order, ["serialize"])
            return original_get(uid, for_update=for_update)

        f.journal.get = get
        f.messaging.acknowledge(ReceiptInput(message_uid=message.uid, correlation_uid=offer.correlation_uid,
                                           milestone=ReceiptMilestone.READ), token="a")


if __name__ == '__main__':
    unittest.main()
