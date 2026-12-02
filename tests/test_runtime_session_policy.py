"""Check exact immutable Session proposal decisions independently of persistence."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
import unittest
from uuid import uuid4

from src.backend.domain.errors.runtime_session import RuntimeSessionConflictError
from src.backend.domain.runtime_session import (
    RuntimeBinding, RuntimeFence, RuntimeSession, SessionMode, SessionProposal,
)
from src.backend.services.runtime_session_policy import plan_session


class RuntimeSessionPolicyTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 2, tzinfo=UTC)
        self.deadline = self.now + timedelta(seconds=10)
        self.binding = RuntimeBinding(*(uuid4() for _ in range(5)))
        self.fence = RuntimeFence(4, 17)
        self.proposal = SessionProposal(None, None, self.fence, uuid4(), RuntimeFence(4, 18))
        self.proof = b"x" * 32
        self.operation = uuid4()

    def plan(self, **changes):
        values = dict(operation_uid=self.operation, stored=self.proposal, echoed=self.proposal,
                      binding=self.binding, stored_binding=self.binding, stored_verifier=self.proof,
                      proof_verifier=self.proof, fence=self.fence, current=None, now=self.now,
                      proof_deadline=self.deadline, proposal_deadline=self.deadline,
                      mode=SessionMode.CREATE)
        values.update(changes)
        return plan_session(**values)

    def test_use_exact_proposed_uid_and_fence_and_fresh_start(self):
        session = self.plan()
        self.assertEqual(session.uid,self.proposal.proposed_session_uid)
        self.assertEqual(session.operation_uid,self.operation)
        self.assertEqual(session.fence,RuntimeFence(4,18))
        self.assertEqual(session.lease_expires_at,self.now+timedelta(seconds=60))
        self.assertNotIn(repr(self.proof),repr(session))

    def test_stale_or_tampered_values_do_not_rebase(self):
        for changes in (
            dict(echoed=replace(self.proposal, proposed_session_uid=uuid4())),
            dict(echoed=replace(self.proposal, proposed_fence=RuntimeFence(4,19))),
            dict(fence=RuntimeFence(4,18)), dict(fence=RuntimeFence(5,17)),
            dict(binding=replace(self.binding,association_uid=uuid4())),
            dict(binding=replace(self.binding,authentication_key_uid=uuid4())),
            dict(proof_verifier=b"y"*32), dict(now=self.deadline),
        ):
            with self.subTest(changes=changes), self.assertRaises(RuntimeSessionConflictError):
                self.plan(**changes)

    def test_same_observed_slot_can_expire_before_create(self):
        existing = RuntimeSession(uuid4(),uuid4(),self.binding,self.fence,self.proof,
                                  self.now-timedelta(seconds=60),self.now)
        proposed = replace(self.proposal,expected_session_uid=existing.uid,
                           expected_session_lease_expires_at=self.now)
        result = self.plan(current=existing,stored=proposed,echoed=proposed)
        self.assertEqual(result.fence,RuntimeFence(4,18))
        with self.assertRaises(RuntimeSessionConflictError):
            self.plan(current=replace(existing,lease_expires_at=self.deadline),stored=proposed,echoed=proposed)

    def test_replacement_uses_current_lease_with_exact_old_slot_and_approval(self):
        observed = self.now+timedelta(seconds=5)
        existing = RuntimeSession(uuid4(),uuid4(),self.binding,self.fence,self.proof,
                                  self.now-timedelta(seconds=20),self.deadline)
        proposed = replace(self.proposal,expected_session_uid=existing.uid,
                           expected_session_lease_expires_at=observed)
        evidence = dict(current=existing,stored=proposed,echoed=proposed,mode=SessionMode.REPLACE)
        with self.assertRaises(RuntimeSessionConflictError):
            self.plan(**evidence)
        with self.assertRaises(RuntimeSessionConflictError):
            self.plan(**evidence,approval_deadline=self.now)
        replaced = self.plan(**evidence,approval_deadline=self.deadline)
        self.assertEqual(replaced.uid,proposed.proposed_session_uid)
        self.assertEqual(replaced.fence,proposed.proposed_fence)
        with self.assertRaises(RuntimeSessionConflictError):
            self.plan(**(evidence | {"current": replace(existing,uid=uuid4())}),approval_deadline=self.deadline)
