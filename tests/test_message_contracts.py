"""Focused native contract checks; no Runtime, datastore or host evidence."""

from dataclasses import FrozenInstanceError, fields, replace
from datetime import UTC, datetime, timedelta
import unittest
from uuid import uuid4

from src.backend.domain.errors.messaging import MessageInvariantError
from src.backend.domain.message import Envelope, Message, MessageStatus, Participant, ParticipantKind
from src.backend.domain.role_assignment import RoleAssignment


class MessageContracts(unittest.TestCase):
    """Exercise meaningful immutable-value and monotonic evidence invariants."""

    def setUp(self):
        self.at = datetime(2026, 12, 6, 18, tzinfo=UTC)
        self.message = Message(
            uuid4(), uuid4(), Participant(ParticipantKind.OWNER),
            Participant(ParticipantKind.PROJECT_ROLE, uuid4()), "Please review.", self.at,
        )

    def test_exact_shape_and_complete_immutable_equality(self):
        self.assertEqual(
            [f.name for f in fields(Message)],
            ["uid", "project_uid", "sender", "recipient", "content", "created_datetime", "reply_to_uid"],
        )
        self.assertEqual(replace(self.message), self.message)
        for field, value in (
            ("uid", uuid4()), ("project_uid", uuid4()), ("sender", self.message.recipient),
            ("recipient", Participant(ParticipantKind.PROJECT_ROLE, uuid4())),
            ("content", "Changed"), ("created_datetime", self.at + timedelta(seconds=1)),
            ("reply_to_uid", uuid4()),
        ):
            with self.subTest(field=field):
                self.assertNotEqual(replace(self.message, **{field:value}), self.message)
        with self.assertRaises(FrozenInstanceError):
            self.message.content = "Changed"

    def test_envelope_has_only_approved_fields_and_fixed_message(self):
        envelope = Envelope(self.message, MessageStatus.PENDING, self.at)
        self.assertEqual([f.name for f in fields(Envelope)],
                         ["message", "status", "accepted_datetime", "delivered_datetime", "read_datetime"])
        self.assertEqual(tuple(MessageStatus),
                         (MessageStatus.PENDING, MessageStatus.DELIVERED, MessageStatus.READ))
        with self.assertRaises(MessageInvariantError):
            envelope.message = replace(self.message, content="Changed")
        with self.assertRaises(MessageInvariantError):
            envelope.status = MessageStatus.READ
        with self.assertRaises(MessageInvariantError):
            del envelope.message
        self.assertIs(envelope.message, self.message)

    def test_monotonic_repeated_and_late_evidence(self):
        envelope = Envelope(self.message, MessageStatus.PENDING, self.at)
        delivered = self.at + timedelta(seconds=1)
        read = self.at + timedelta(seconds=2)
        envelope.mark_delivered(delivered)
        envelope.mark_read(read)
        envelope.mark_delivered(read + timedelta(seconds=9))
        envelope.mark_read(read + timedelta(seconds=10))
        self.assertEqual((envelope.status, envelope.delivered_datetime, envelope.read_datetime),
                         (MessageStatus.READ, delivered, read))
        self.assertEqual(replace(envelope), envelope)

    def test_consumption_can_establish_both_milestones(self):
        envelope = Envelope(self.message, MessageStatus.PENDING, self.at)
        at = self.at + timedelta(seconds=1)
        envelope.mark_read(at)
        self.assertEqual((envelope.status, envelope.delivered_datetime, envelope.read_datetime),
                         (MessageStatus.READ, at, at))

    def test_inconsistent_reconstitution_and_regressive_times_are_rejected(self):
        with self.assertRaises(MessageInvariantError):
            Envelope(self.message, MessageStatus.READ, self.at)
        with self.assertRaises(MessageInvariantError):
            Envelope(self.message, MessageStatus.PENDING, self.at, self.at)
        envelope = Envelope(self.message, MessageStatus.PENDING, self.at)
        with self.assertRaises(MessageInvariantError):
            envelope.mark_delivered(self.at - timedelta(seconds=1))
        self.assertEqual(envelope.status, MessageStatus.PENDING)

    def test_owner_and_role_references_never_encode_runtime_addresses(self):
        with self.assertRaises(MessageInvariantError):
            Participant(ParticipantKind.OWNER, uuid4())
        with self.assertRaises(MessageInvariantError):
            Participant(ParticipantKind.PROJECT_ROLE)
        with self.assertRaises(MessageInvariantError):
            replace(self.message, recipient=Participant(ParticipantKind.OWNER))

    def test_assignment_history_is_independent_of_session_and_connectivity(self):
        assignment = RoleAssignment(uuid4(), self.message.recipient.project_role_uid, uuid4(), self.at)
        self.assertTrue(assignment.active)
        closed = replace(assignment, released_datetime=self.at + timedelta(seconds=5))
        self.assertFalse(closed.active)
        self.assertEqual((closed.uid, closed.runtime_uid, closed.project_role_uid),
                         (assignment.uid, assignment.runtime_uid, assignment.project_role_uid))


if __name__ == "__main__":
    unittest.main()
