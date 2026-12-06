"""Check the small retry/recovery policy using explicit fakes, not host/SQL proof."""

from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
import unittest
from uuid import uuid4

from src.backend.domain.communication import HandoffOutcome
from src.backend.domain.errors.messaging import CommunicationDeniedError
from src.backend.domain.message import MessageStatus, Participant, ParticipantKind
from src.backend.services.models.communications import HandoffReport
import tests.test_communications as fixtures


class DeliveryReliabilityContracts(unittest.TestCase):
    def setUp(self):
        self.context = 'fixture-retained-context'
        self.f = fixtures.CommunicationTests()
        self.f.setUp()
        f = self.f
        self.delivery = f.delivery
        self.delivery._queue = SimpleNamespace(offer=f.messaging._queue.offer, rebuild=self.rebuild)
        self.rebuilt = None
        f.journal.pending_recovery = lambda limit: tuple(f.journal.entries.values())[:limit]
        f.journal.save_delivery = self.save

    def save(self, entry):
        self.assertGreater(self.f.storage.depth, 0)
        self.f.journal.entries[entry.envelope.message.uid] = entry

    def rebuild(self, uids):
        self.assertEqual(self.f.storage.depth, 0)
        self.rebuilt = uids

    def pending(self, *, idempotent=True):
        f = self.f
        message = f.prepare()
        f.messaging.submit_message(message, owner=f.owner)
        offer = self.delivery.take_next(token="a", idempotent_acceptance=idempotent, host_context_ref=self.context)
        return message, offer, f.journal.entries[message.uid].attempts[-1]

    def test_uncertain_retry_keeps_the_exact_offer_and_has_a_finite_budget(self):
        f = self.f
        message, offer, attempt = self.pending()
        self.assertFalse(attempt.can_retry(f.now, f.runtime_a.uid, f.assignment_a.uid,
                                          idempotent_acceptance=True, host_context_ref=self.context))
        self.assertFalse(attempt.requires_review(f.runtime_a.uid, f.assignment_a.uid,
                                                idempotent_acceptance=True, host_context_ref=self.context))
        f.now += timedelta(seconds=120)
        self.assertTrue(attempt.can_retry(f.now, f.runtime_a.uid, f.assignment_a.uid,
                                         idempotent_acceptance=True, host_context_ref=self.context))
        self.assertFalse(attempt.can_retry(f.now, f.runtime_b.uid, f.assignment_b.uid,
                                          idempotent_acceptance=True, host_context_ref=self.context, manual=True))
        retried = attempt.reoffered(f.now)
        self.assertEqual((retried.message_uid, retried.correlation_uid), (message.uid, offer.correlation_uid))
        self.assertEqual(retried.offer_count, 2)
        exhausted = replace(retried, offer_count=3)
        f.now += timedelta(seconds=120)
        self.assertFalse(exhausted.can_retry(f.now, f.runtime_a.uid, f.assignment_a.uid,
                                            idempotent_acceptance=True, host_context_ref=self.context))
        self.assertTrue(exhausted.can_retry(f.now, f.runtime_a.uid, f.assignment_a.uid,
                                           idempotent_acceptance=True, host_context_ref=self.context, manual=True))
        granted = replace(exhausted, retry_requested=True).reoffered(f.now)
        self.assertFalse(granted.retry_requested)
        self.assertFalse(granted.can_retry(f.now + timedelta(seconds=120), f.runtime_a.uid,
                                          f.assignment_a.uid, idempotent_acceptance=True,
                                          host_context_ref=self.context))
        self.assertTrue(granted.can_retry(f.now + timedelta(seconds=120), f.runtime_a.uid,
                                         f.assignment_a.uid, idempotent_acceptance=True,
                                         host_context_ref=self.context, manual=True))
        self.assertFalse(attempt.can_retry(f.now, f.runtime_a.uid, f.assignment_a.uid,
                                          idempotent_acceptance=True, host_context_ref="new-empty-context", manual=True))
        self.assertFalse(replace(attempt, host_context_ref="").can_retry(
            f.now, f.runtime_a.uid, f.assignment_a.uid, idempotent_acceptance=True,
            host_context_ref=self.context, manual=True))

    def test_non_acceptance_can_follow_the_role_but_permanent_failure_cannot(self):
        f = self.f
        _, _, attempt = self.pending()
        known = attempt.reported(HandoffOutcome.NOT_ACCEPTED, f.now)
        f.now += timedelta(seconds=5)
        self.assertTrue(known.can_retry(f.now, uuid4(), uuid4(), idempotent_acceptance=False))
        permanent = known.reported(HandoffOutcome.PERMANENT_FAILURE, f.now)
        self.assertFalse(permanent.can_retry(f.now + timedelta(seconds=300), f.runtime_a.uid,
                                            f.assignment_a.uid, idempotent_acceptance=True, host_context_ref=self.context, manual=True))
        self.assertEqual(permanent.reported(HandoffOutcome.NOT_ACCEPTED, f.now), permanent)
        self.assertEqual(set(MessageStatus), {MessageStatus.PENDING, MessageStatus.DELIVERED, MessageStatus.READ})

    def test_report_requires_exact_runtime_and_current_offer_count(self):
        f = self.f
        message, offer, attempt = self.pending()
        report = HandoffReport(message_uid=message.uid, correlation_uid=offer.correlation_uid,
                               offer_count=1, outcome=HandoffOutcome.NOT_ACCEPTED)
        with self.assertRaises(CommunicationDeniedError):
            self.delivery.report_outcome(report, token="b")
        self.save_in_scope(replace(f.journal.entries[message.uid], attempts=(replace(attempt, offer_count=2),)))
        with self.assertRaises(CommunicationDeniedError):
            self.delivery.report_outcome(report, token="a")
        result = self.delivery.report_outcome(report.model_copy(update={"offer_count": 2}), token="a")
        self.assertEqual(result.status, MessageStatus.PENDING)
        self.assertEqual(f.journal.entries[message.uid].attempts[-1].outcome, HandoffOutcome.NOT_ACCEPTED)
        result.mark_delivered(f.now)
        late = self.delivery.report_outcome(report, token="a")
        self.assertEqual(late.status, MessageStatus.DELIVERED)

    def save_in_scope(self, entry):
        with self.delivery._transactions.transaction():
            self.save(entry)

    def test_owner_retry_commits_one_safe_request_before_queue_io(self):
        f = self.f
        message, _, attempt = self.pending()
        with self.assertRaises(CommunicationDeniedError):
            self.delivery.request_retry(message.uid, owner=f.owner)
        f.now += timedelta(seconds=120)
        f.queued.clear()
        result = self.delivery.request_retry(message.uid, owner=f.owner)
        entry = f.journal.entries[message.uid]
        self.assertEqual(result.message, message)
        self.assertTrue(entry.attempts[-1].retry_requested)
        self.assertEqual(entry.attempts[-1].correlation_uid, attempt.correlation_uid)
        self.assertEqual(f.queued, [message.uid])

    def test_manual_request_does_not_override_missing_idempotency(self):
        f = self.f
        message, _, _ = self.pending(idempotent=False)
        f.now += timedelta(seconds=300)
        with self.assertRaises(CommunicationDeniedError):
            self.delivery.request_retry(message.uid, owner=f.owner)

    def test_recovery_keeps_orphans_and_unsafe_attempts_in_the_journal(self):
        f = self.f
        unsafe, _, _ = self.pending(idempotent=False)
        available = f.prepare(recipient=Participant(ParticipantKind.PROJECT_ROLE, f.role_b.uid))
        f.messaging.submit_message(available, owner=f.owner)
        f.now += timedelta(seconds=300)
        self.assertEqual(self.delivery.recover(), 1)
        self.assertEqual(self.rebuilt, (available.uid,))
        f.storage.assignments.clear()
        self.assertEqual(self.delivery.recover(), 0)
        self.assertEqual(self.rebuilt, ())
        self.assertEqual(set(f.journal.entries), {unsafe.uid, available.uid})


if __name__ == "__main__":
    unittest.main()
