"""Exercise communication sequencing/authority; fakes are not host/SQL evidence."""

from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
import unittest
from uuid import uuid4

from src.backend.domain.administration import OwnerAuthority
from src.backend.domain.communication import HostReceipt, JournalEntry, ReceiptMilestone
from src.backend.domain.errors.messaging import (
    CommunicationDeniedError, DeliveryUnavailableError, MessageConflictError, MessageInvariantError,
)
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.message import Message, MessageStatus, Participant, ParticipantKind
from src.backend.domain.node_status import NodeAvailability
from src.backend.domain.project import ProjectState
from src.backend.domain.registry import Node
from src.backend.domain.runtime_credential import RuntimeCredential
from src.backend.domain.runtime_participation import ConnectionState, NodeConfiguration, RuntimeAuthority
from src.backend.infrastructure.adapters.runtime_delivery import deliver_to_host
from src.backend.services.lighthouse_node.conversation_service import ConversationService
from src.backend.services.lighthouse_node.delivery_service import DeliveryService
from src.backend.services.lighthouse_node.messaging_service import MessagingService
from src.backend.services.models.communications import MessageDraft, ReceiptInput
from src.backend.services.models.runtime_participation import RuntimeAccessView
import tests.test_project_participation as participation_tests


class Journal:
    def __init__(self, storage):
        self.storage, self.entries = storage, {}

    def serialize_changes(self):
        assert self.storage.depth

    def get(self, uid, *, for_update=False):
        assert self.storage.depth
        return self.entries.get(uid)

    def accept(self, envelope, submission):
        assert self.storage.depth
        old = self.entries.get(envelope.message.uid)
        if old:
            if old.envelope.message != envelope.message:
                raise MessageConflictError()
            return old.envelope
        self.entries[envelope.message.uid] = JournalEntry(envelope, submission)
        return envelope

    def pending(self, role_uid, limit=100, *, after=None):
        assert self.storage.depth
        key = lambda entry: (entry.envelope.accepted_datetime, entry.envelope.message.uid)
        rows = (entry for entry in self.entries.values() if entry.envelope.status is MessageStatus.PENDING
                and entry.envelope.message.recipient.project_role_uid == role_uid
                and (after is None or key(entry) > after))
        return tuple(sorted(rows, key=key)[:limit])

    def save_delivery(self, entry):
        assert self.storage.depth
        self.entries[entry.envelope.message.uid] = entry

    def save_envelope(self, envelope):
        assert self.storage.depth
        self.entries[envelope.message.uid] = replace(self.entries[envelope.message.uid], envelope=envelope)

    def conversation(self, project_uid, participant, limit):
        return tuple(e for e in self.entries.values() if e.envelope.message.project_uid == project_uid
                     and (participant is None or participant in (e.envelope.message.sender, e.envelope.message.recipient)))[-limit:]


class CommunicationTests(unittest.TestCase):
    def setUp(self):
        # Reuse the explicit role-administration fixture, not its tests.
        self.roles_fixture = participation_tests.ProjectParticipationTests()
        self.roles_fixture.setUp()
        f = self.roles_fixture
        self.storage = f.storage
        self.owner = OwnerAuthority()
        self.now = datetime(2026, 12, 6, 19, tzinfo=UTC)
        self.role_a, self.role_b = f.role("Lead"), f.role("Engineer")
        self.runtime_a, self.runtime_b = f.runtime("Codex A"), f.runtime("Codex B")
        self.assignment_a, self.assignment_b = f.assign(self.role_a, self.runtime_a), f.assign(self.role_b, self.runtime_b)
        self.node = Node(uuid4(), uuid4())
        self.mode = NodeAvailability.ENABLED
        self.authorities, self.accesses = {}, {}
        for token, runtime in (("a", self.runtime_a), ("b", self.runtime_b)):
            key = RuntimeCredential(uuid4(), runtime.uid, b"fake public", self.now)
            current = replace(runtime, node_uid=self.node.uid, credential_ref=key.uid)
            self.authorities[runtime.uid] = RuntimeAuthority(current, key)
            self.accesses[token] = RuntimeAccessView(runtime_uid=runtime.uid, credential_uid=key.uid,
                expires_datetime=self.now+timedelta(seconds=60), connection_state=ConnectionState.CONNECTED)
        self.journal = Journal(self.storage)
        self.wakeups, self.wakeups_down, self.commit_fails = [], False, False
        outer = self

        @contextmanager
        def transaction(*, read_only=False):
            assert not outer.storage.depth
            snapshot = deepcopy(outer.journal.entries)
            outer.storage.depth += 1
            try:
                yield
                if outer.commit_fails:
                    raise PersistenceError()
            except Exception:
                outer.journal.entries = snapshot
                raise
            finally:
                outer.storage.depth -= 1

        def access(token):
            self.assertEqual(self.storage.depth, 0, "Session/Redis lookup must be outside SQL")
            return self.accesses[token]

        def publish(project_uid):
            self.assertEqual(self.storage.depth, 0, "Wake-up must follow commit")
            if self.wakeups_down:
                raise DeliveryUnavailableError()
            self.wakeups.append(project_uid)

        nodes = SimpleNamespace(get_configuration=lambda: NodeConfiguration(self.node, self.mode),
                                get_authority=self.authorities.get)
        transactions = SimpleNamespace(transaction=transaction)
        runtime = SimpleNamespace(get_access=access)
        self.messaging = MessagingService(self.journal, self.storage, nodes, transactions, runtime,
                                          clock=lambda:self.now, wakeups=SimpleNamespace(publish=publish))
        self.delivery = DeliveryService(self.journal, self.storage, nodes, transactions, runtime,
                                        clock=lambda:self.now, wakeups=SimpleNamespace(publish=publish))
        self.conversations = ConversationService(self.journal, self.storage, nodes, transactions, runtime)

    def prepare(self, *, token=None, recipient=None, content="Review this."):
        return self.messaging.prepare_message(MessageDraft(project_uid=self.storage.project.uid,
            recipient=recipient or Participant(ParticipantKind.PROJECT_ROLE, self.role_a.uid), content=content),
            token=token, owner=self.owner if token is None else None)

    def test_prepare_is_not_persistent_and_submit_is_idempotent_after_commit(self):
        message = self.prepare()
        self.assertEqual(self.journal.entries, {})
        accepted = self.messaging.submit_message(message, owner=self.owner)
        self.assertEqual(accepted.status, MessageStatus.PENDING)
        self.assertEqual(self.wakeups, [message.project_uid])
        self.assertEqual(self.messaging.submit_message(message, owner=self.owner), accepted)
        self.assertEqual(self.wakeups, [message.project_uid])
        with self.assertRaises(MessageConflictError):
            self.messaging.submit_message(replace(message, content="Different"), owner=self.owner)

    def test_direct_valid_submit_does_not_require_prepare_or_dedupe_content(self):
        """Provenance stays optional; sender authority and original creation still matter."""
        message = Message(uuid4(), self.storage.project.uid,
            Participant(ParticipantKind.PROJECT_ROLE, self.role_a.uid),
            Participant(ParticipantKind.PROJECT_ROLE, self.role_b.uid), "Same requested action",
            self.now - timedelta(days=1))
        accepted = self.messaging.submit_message(message, token="a")
        self.assertEqual(accepted.message, message)
        self.assertEqual(accepted.accepted_datetime, self.now)
        self.assertEqual(self.messaging.submit_message(message, token="a"), accepted)
        with self.assertRaises(MessageConflictError):
            self.messaging.submit_message(replace(message, created_datetime=self.now), token="a")
        second = replace(message, uid=uuid4())
        self.assertEqual(self.messaging.submit_message(second, token="a").message, second)
        self.assertEqual(set(self.journal.entries), {message.uid, second.uid})
        self.storage.assignments[self.assignment_a.uid] = replace(self.assignment_a, released_datetime=self.now)
        with self.assertRaises(CommunicationDeniedError):
            self.messaging.submit_message(message, token="a")

    def test_fresh_project_and_sender_authority_are_required(self):
        message = self.prepare(token="a", recipient=Participant(ParticipantKind.OWNER))
        self.assertEqual(message.sender, Participant(ParticipantKind.PROJECT_ROLE, self.role_a.uid))
        with self.assertRaises(CommunicationDeniedError):
            self.messaging.submit_message(replace(message, sender=Participant(ParticipantKind.PROJECT_ROLE, self.role_b.uid)), token="a")
        self.storage.project = replace(self.storage.project, state=ProjectState.INACTIVE)
        with self.assertRaises(CommunicationDeniedError):
            self.messaging.submit_message(message, token="a")

    def test_owner_inbox_delivery_and_explicit_view_are_distinct(self):
        message = self.prepare(token="a", recipient=Participant(ParticipantKind.OWNER))
        envelope = self.messaging.submit_message(message, token="a")
        self.assertEqual(envelope.status, MessageStatus.DELIVERED)
        self.assertIsNone(envelope.read_datetime)
        self.now += timedelta(seconds=1)
        self.messaging.owner_read(message.uid, owner=self.owner)
        self.assertEqual(envelope.status, MessageStatus.READ)
        self.assertEqual(self.wakeups, [message.project_uid, message.project_uid])

    def test_correlated_late_read_survives_closed_assignment_without_new_role_authority(self):
        message = self.prepare()
        self.messaging.submit_message(message, owner=self.owner)
        offer = self.delivery.take_next(token="a")
        attempt = self.journal.entries[message.uid].attempts[0]
        self.assertEqual((attempt.runtime_uid, attempt.role_assignment_uid), (self.runtime_a.uid, self.assignment_a.uid))
        self.assertEqual(self.journal.entries[message.uid].envelope.status, MessageStatus.PENDING)
        self.assertIsNone(self.delivery.take_next(token="a"))
        receipt = ReceiptInput(message_uid=message.uid, correlation_uid=offer.correlation_uid, milestone=ReceiptMilestone.READ)
        with self.assertRaises(CommunicationDeniedError):
            self.messaging.acknowledge(receipt, token="b")
        self.storage.assignments[self.assignment_a.uid] = replace(self.assignment_a, released_datetime=self.now)
        self.storage.project = replace(self.storage.project, state=ProjectState.INACTIVE)
        self.accesses["a-reconnected"] = self.accesses.pop("a")
        self.now += timedelta(seconds=2)
        envelope = self.messaging.acknowledge(receipt, token="a-reconnected")
        self.assertEqual((envelope.status, envelope.delivered_datetime, envelope.read_datetime),
                         (MessageStatus.READ, self.now, self.now))
        self.now += timedelta(seconds=2)
        self.messaging.acknowledge(receipt.model_copy(update={"milestone":ReceiptMilestone.DELIVERED}), token="a-reconnected")
        self.assertNotEqual(envelope.delivered_datetime, self.now)
        self.assertEqual(len(self.journal.entries[message.uid].attempts), 1)
        self.authorities[self.runtime_a.uid] = replace(self.authorities[self.runtime_a.uid], credential=None)
        with self.assertRaises(CommunicationDeniedError):
            self.messaging.acknowledge(receipt, token="a-reconnected")

    def test_missed_wakeup_does_not_erase_acceptance_and_rollback_never_publishes(self):
        self.wakeups_down = True
        message = self.prepare()
        self.assertEqual(self.messaging.submit_message(message, owner=self.owner).status, MessageStatus.PENDING)
        self.assertIn(message.uid, self.journal.entries)
        self.wakeups_down = False
        self.commit_fails = True
        with self.assertRaises(PersistenceError):
            self.messaging.submit_message(replace(message, uid=uuid4()), owner=self.owner)
        self.assertEqual(len(self.journal.entries), 1)
        self.assertEqual(self.wakeups, [])

    def test_role_history_hides_internal_attribution_and_unrelated_conversations(self):
        to_a = self.prepare()
        to_b = self.prepare(recipient=Participant(ParticipantKind.PROJECT_ROLE, self.role_b.uid))
        for message in (to_a, to_b):
            self.messaging.submit_message(message, owner=self.owner)
        view = self.conversations.runtime_history(self.storage.project.uid, token="a")
        self.assertEqual(tuple(e.message.uid for e in view.messages), (to_a.uid,))
        self.assertNotIn("runtime_uid", view.model_dump_json())
        self.assertEqual(len(self.conversations.owner_history(self.storage.project.uid, owner=self.owner)), 2)

    def test_node_suspension_or_disconnecting_blocks_claim_but_not_accepted_history(self):
        message = self.prepare()
        self.messaging.submit_message(message, owner=self.owner)
        self.mode = NodeAvailability.SUSPENDED
        self.assertIsNone(self.delivery.take_next(token="a"))
        self.mode = NodeAvailability.ENABLED
        self.accesses["a"] = self.accesses["a"].model_copy(update={"connection_state":ConnectionState.DISCONNECTING})
        self.assertIsNone(self.delivery.take_next(token="a"))
        self.assertEqual(self.journal.entries[message.uid].attempts, ())

    def test_host_receipt_must_match_the_offered_message_and_attempt(self):
        message = self.prepare()
        self.messaging.submit_message(message, owner=self.owner)
        offer = self.delivery.take_next(token="a")
        self.assertIsNone(deliver_to_host(offer, SimpleNamespace(accept=lambda value:None)))
        receipt = HostReceipt(message.uid, offer.correlation_uid, ReceiptMilestone.DELIVERED)
        self.assertIs(deliver_to_host(offer, SimpleNamespace(accept=lambda value: receipt)), receipt)
        for mismatch in (replace(receipt, message_uid=uuid4()), replace(receipt, correlation_uid=uuid4())):
            with self.subTest(mismatch=mismatch), self.assertRaises(MessageInvariantError):
                deliver_to_host(offer, SimpleNamespace(accept=lambda value: mismatch))


if __name__ == "__main__":
    unittest.main()
