"""Check immutable Dot event mapping without callbacks, credentials or a model."""

from dataclasses import replace
from datetime import UTC, datetime
import unittest
from uuid import uuid4

from src.backend.domain.communication import DeliveryOffer
from src.backend.domain.message import Message, Participant, ParticipantKind
from src.backend.infrastructure.adapters.dot_context import context_reference, delivery_event, EVENT_NAME


class DotContextTests(unittest.TestCase):
    """Keep identity, correlation, role privacy and event transport distinct."""

    def setUp(self):
        self.context_uid = uuid4()
        self.offer = DeliveryOffer(Message(uuid4(), uuid4(), Participant(ParticipantKind.OWNER),
            Participant(ParticipantKind.PROJECT_ROLE, uuid4()), "Synthetic input", datetime.now(UTC)), uuid4())

    def test_event_preserves_all_message_fields_and_original_correlation(self):
        event = delivery_event(self.offer, self.context_uid)
        self.assertEqual(event["eventId"], str(self.offer.correlation_uid))
        self.assertEqual(event["name"], EVENT_NAME)
        self.assertEqual(event["timestamp"], self.offer.message.created_datetime.isoformat())
        self.assertEqual(event["data"]["correlation_uid"], str(self.offer.correlation_uid))
        self.assertEqual(event["data"]["message"]["content"], self.offer.message.content)
        self.assertEqual(set(event["data"]["message"]),
                         {"uid", "project_uid", "sender", "recipient", "content", "created_datetime"})
        self.assertEqual(event["data"]["message"]["recipient"],
                         {"project_role_uid": str(self.offer.message.recipient.project_role_uid)})
        reply = replace(self.offer, message=replace(self.offer.message, reply_to_uid=uuid4()))
        self.assertEqual(delivery_event(reply, self.context_uid)["data"]["message"]["reply_to_uid"],
                         str(reply.message.reply_to_uid))

    def test_reoffer_keeps_input_identical_without_transient_attempt_fields(self):
        self.assertEqual(delivery_event(self.offer, self.context_uid),
                         delivery_event(replace(self.offer, offer_count=3), self.context_uid))
        self.assertEqual(set(delivery_event(self.offer, self.context_uid)["data"]),
                         {"context_uid", "message", "correlation_uid"})

    def test_context_is_separate_from_message_and_changes_only_with_binding(self):
        reference = context_reference(self.context_uid)
        self.assertEqual(reference, "dot:" + str(self.context_uid))
        self.assertNotEqual(reference, context_reference(uuid4()))
        self.assertEqual(delivery_event(self.offer, self.context_uid)["data"]["context_uid"], str(self.context_uid))
