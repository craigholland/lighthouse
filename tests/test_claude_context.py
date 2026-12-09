"""Check exact retained-context evidence without SDK, credentials or model calls."""

from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
import unittest
from uuid import uuid4

from src.backend.domain.communication import DeliveryDisposition, DeliveryOffer, ReceiptMilestone
from src.backend.domain.message import Message, Participant, ParticipantKind
from src.backend.infrastructure.adapters.claude_context import context_reference, input_text, retained_receipt


class ClaudeContextTests(unittest.TestCase):
    """Keep working-context identity, immutable input and milestones independent."""

    def setUp(self):
        self.session = str(uuid4())
        self.offer = DeliveryOffer(Message(uuid4(), uuid4(), Participant(ParticipantKind.OWNER),
            Participant(ParticipantKind.PROJECT_ROLE, uuid4()), "Synthetic input", datetime.now(UTC)), uuid4(),
            disposition=DeliveryDisposition.NEW_INPUT)

    def row(self, **changes):
        """Use only fields published by the supported SDK SessionMessage value."""
        fields = dict(type="user", session_id=self.session, parent_tool_use_id=None,
                      message={"role": "user", "content": input_text(self.offer)})
        return SimpleNamespace(**(fields | changes))

    def test_retry_has_identical_input_and_positive_evidence_is_only_delivered(self):
        retry = replace(self.offer, offer_count=2)
        self.assertEqual(input_text(self.offer), input_text(retry))
        self.assertNotIn("offer_count", input_text(retry))
        receipt = retained_receipt(retry, self.session, [self.row()])
        self.assertEqual((receipt.message_uid, receipt.correlation_uid, receipt.milestone),
                         (self.offer.message.uid, self.offer.correlation_uid, ReceiptMilestone.DELIVERED))
        self.assertEqual(context_reference(self.session), "claude:" + self.session)

    def test_absence_wrong_context_assistant_and_tool_evidence_remain_uncertain(self):
        for rows in ([], [self.row(session_id=str(uuid4()))], [self.row(type="assistant")],
                     [self.row(parent_tool_use_id="synthetic-tool")],
                     [self.row(message={"role": "user", "content": [{"type": "tool_result", "content": input_text(self.offer)}]})]):
            with self.subTest(rows=rows):
                self.assertIsNone(retained_receipt(self.offer, self.session, rows))

    def test_changed_correlation_or_content_cannot_reuse_positive_uid_evidence(self):
        for changed in (replace(self.offer, correlation_uid=uuid4()),
                        replace(self.offer, message=replace(self.offer.message, content="Changed"))):
            with self.subTest(changed=changed):
                self.assertIsNone(retained_receipt(changed, self.session, [self.row()]))
        conflict = self.row(message={"role": "user", "content": input_text(self.offer).replace("Synthetic input", "Changed")})
        self.assertIsNone(retained_receipt(self.offer, self.session, [self.row(), conflict]))

    def test_single_text_block_matches_but_malformed_input_is_not_negative_proof(self):
        row = self.row(message={"role": "user", "content": [{"type": "text", "text": input_text(self.offer)}]})
        self.assertIsNotNone(retained_receipt(self.offer, self.session, [row]))
        malformed = self.row(message={"role": "user", "content": "LIGHTHOUSE_INPUT malformed"})
        self.assertIsNone(retained_receipt(self.offer, self.session, [malformed]))
