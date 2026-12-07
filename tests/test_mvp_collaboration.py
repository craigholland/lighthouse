"""Check acceptance-helper discrimination; synthetic values are not live Runtime proof."""

import unittest
from uuid import uuid4

from lighthouse.common.v1 import communication_pb2 as wire
from lighthouse.node.administration.v1 import administration_pb2 as node
from lighthouse.node.runtime.v1 import runtime_pb2 as runtime

from tools.check_mvp_collaboration import check_collaboration


class CollaborationEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.project, self.seed = str(uuid4()), str(uuid4())
        self.participants = {key: (str(uuid4()), str(uuid4()), str(uuid4()), prefix + str(uuid4()))
                             for key, prefix in (("codex_a", "codex:"), ("dot", "dot:"),
                                                 ("codex_b", "codex:"), ("claude", "claude:"))}
        self.observations = [node.RuntimeOperationalView(runtime_uid=row[0], connection_state=runtime.CONNECTION_STATE_CONNECTED)
                             for row in self.participants.values()]
        self.entries = []
        lead = self.participants["codex_a"]
        self.add(None, lead, "", self.seed)
        for key in ("dot", "codex_b", "claude"):
            peer = self.participants[key]
            request = self.add(lead, peer, self.seed)
            self.add(peer, lead, request.envelope.message.uid)
        self.add(lead, None, self.seed, content="Completed small collaboration")
        self.entries[-1].envelope.message.created_datetime.seconds = 4
        self.entries[-1].envelope.accepted_datetime.seconds = 5
        self.entries[-1].envelope.delivered_datetime.seconds = 6
        self.entries[-1].envelope.read_datetime.seconds = 7

    def add(self, sender, recipient, reply_to, uid=None, *, content="Synthetic evidence"):
        entry = wire.OwnerJournalEntry(envelope=wire.Envelope(status=wire.MESSAGE_STATUS_READ))
        msg = entry.envelope.message
        msg.uid, msg.project_uid, msg.content = uid or str(uuid4()), self.project, content
        msg.created_datetime.seconds = 1
        if reply_to:
            msg.reply_to_uid = reply_to
        if sender is None:
            msg.sender.owner.SetInParent()
        else:
            msg.sender.project_role_uid = sender[1]
            entry.submission.runtime_uid, entry.submission.role_assignment_uid = sender[0], sender[2]
        if recipient is None:
            msg.recipient.owner.SetInParent()
        else:
            msg.recipient.project_role_uid = recipient[1]
            entry.attempts.add(message_uid=msg.uid, runtime_uid=recipient[0], role_assignment_uid=recipient[2],
                               correlation_uid=str(uuid4()), host_context_ref=recipient[3])
        entry.envelope.accepted_datetime.seconds = 1
        entry.envelope.delivered_datetime.seconds = 2
        entry.envelope.read_datetime.seconds = 3
        self.entries.append(entry)
        return entry

    def check(self):
        check_collaboration(self.entries, self.observations, project_uid=self.project,
                            participants=self.participants, owner_request_uid=self.seed,
                            owner_report="Completed small collaboration")

    def test_complete_scoped_exchange_and_four_current_connections(self):
        self.check()

    def test_registration_or_partial_exchange_cannot_replace_participation(self):
        self.observations[-1].ClearField("connection_state")
        with self.assertRaisesRegex(ValueError, "current authenticated"):
            self.check()
        self.observations[-1].connection_state = runtime.CONNECTION_STATE_CONNECTED
        self.entries.pop(2)
        with self.assertRaisesRegex(ValueError, "eight distinct"):
            self.check()

    def test_wrong_attribution_or_context_and_extra_replies_do_not_pass(self):
        original = self.entries[2].submission.runtime_uid
        self.entries[2].submission.runtime_uid = self.participants["codex_b"][0]
        with self.assertRaisesRegex(ValueError, "Submission"):
            self.check()
        self.entries[2].submission.runtime_uid = original
        self.entries[1].attempts[0].host_context_ref = "different-context"
        with self.assertRaisesRegex(ValueError, "retained context"):
            self.check()
        self.entries[1].attempts[0].host_context_ref = self.participants["dot"][3]
        self.entries[-1].envelope.message.created_datetime.seconds = 2
        with self.assertRaisesRegex(ValueError, "before consuming"):
            self.check()
        self.entries[-1].envelope.message.created_datetime.seconds = 4
        self.add(self.participants["dot"], None, self.seed)
        with self.assertRaisesRegex(ValueError, "eight distinct"):
            self.check()
