"""Verify journal-first Session sequencing and exact recovery with synthetic I/O."""

from datetime import UTC, datetime, timedelta
import json
import unittest
from uuid import uuid4

from src.backend.domain.errors.runtime_client import (
    RuntimeClientProtocolError, RuntimeJournalHeldError, RuntimeTransportUnconfirmedError,
)
from src.backend.domain.runtime_client_attempt import RuntimeAttemptPhase, RuntimeJournalBinding, RuntimeJournalState
from src.backend.domain.runtime_session import RuntimeBinding
from src.backend.services.contracts.runtime_client import PreparedRuntimeRequest, RuntimeTransportResponse
from src.backend.services.models.runtime_sessions import encode_256
from src.backend.services.runtime_client import RuntimeClientSessions

ORIGIN = "https://runtime.fixture.invalid"


class _Journal:
    """Simulate exact CAS with owned in-memory synthetic records."""

    def __init__(self, state):
        self.state = state
        self.saved = []

    async def load(self, binding, *, deadline):
        return self.state

    async def save(self, state, *, expected_revision, deadline):
        if state.revision != expected_revision + 1 or expected_revision != self.state.revision:
            raise RuntimeJournalHeldError("Stale test revision")
        self.state = state
        self.saved.append(state.phase)


class _Codec:
    """Handle only request shape for sequencing tests, not proof acceptance."""

    async def prepare(self, *, path, body, **context):
        return PreparedRuntimeRequest("POST", ORIGIN + path, body, (("Content-Type", "application/json"),))


class _Transport:
    """Simulate exact typed responses and a lost post-commit mutation response."""

    def __init__(self, journal):
        self.journal = journal
        self.proposed, self.replacement = uuid4(), uuid4()
        self.writes = 0
        self.owner_approved = False
        self.lose = True
        self.wrong_echo = False
        self.start = datetime(2026, 12, 2, tzinfo=UTC)
        self.expires = self.start + timedelta(seconds=60)
        self.committed = None

    async def send(self, request, *, deadline):
        body = json.loads(request.body)
        if request.target.endswith("/challenges"):
            return self._challenge(body)
        if request.target.endswith("/sessions"):
            mode, proposal = body["mode"], body["proposal"]
            phase = self.journal.state.phase
            if mode == "prepare-replacement":
                if phase is not RuntimeAttemptPhase.REPLACEMENT_PROPOSAL_UNCERTAIN:
                    raise AssertionError("Replacement proof not journaled")
                return RuntimeTransportResponse(202, json.dumps({
                    "outcome": None, "current": False, "proposal_operation_uid": body["operation_uid"],
                    "proposal": proposal,
                }).encode())
            self.writes += 1
            if (mode == "create" and (self.writes != 1 or phase is not RuntimeAttemptPhase.CREATE_UNCERTAIN)
                    or mode == "replace" and (self.writes != 2 or phase is not RuntimeAttemptPhase.REPLACEMENT_UNCERTAIN)):
                raise AssertionError("Mutation was repeated or not journaled")
            self.committed = {
                **{k: body[k] for k in ("runtime_uid", "authentication_key_uid", "machine_uid",
                                        "machine_certificate_uid", "association_uid", "operation_uid")},
                "uid": proposal["proposed_session_uid"], "fence": proposal["proposed_fence"],
                "created_at": self.start.isoformat(), "lease_expires_at": self.expires.isoformat(),
            }
            if self.lose:
                raise RuntimeTransportUnconfirmedError("Synthetic response loss")
        if self.committed is None:
            raise AssertionError("No synthetic result")
        return self._reply(outcome="committed", session=self.committed, current=True)

    def _challenge(self, body):
        if self.journal.state.pending_execution is None and body["purpose"] != "session_inspect":
            raise AssertionError("Exact operation was not journaled before issuance")
        if body["purpose"] == "session_replace" and not self.owner_approved:
            return RuntimeTransportResponse(401, b'{"code":"runtime_proof_rejected"}')
        issued = int(self.start.timestamp())
        current_counter = 0 if self.committed is None else self.committed["fence"]["counter"]
        result = {
            **{k: body[k] for k in ("operation_uid", "purpose", "runtime_uid", "authentication_key_uid",
                                    "machine_certificate_uid", "association_uid", "audience")},
            "challenge_uid": str(uuid4()), "nonce": encode_256(b"n" * 32),
            "issued_at": issued, "expires_at": issued+30,
            "current_fence": {"authority_epoch": 1, "counter": current_counter},
        }
        if self.wrong_echo:
            result["machine_certificate_uid"] = str(uuid4())
        if body["purpose"] == "session_create":
            result |= dict(expected_fence={"authority_epoch": 1, "counter": 0},
                           proposed_fence={"authority_epoch": 1, "counter": 1},
                           proposed_session_uid=str(self.proposed))
        elif body["purpose"] in ("session_replacement_proposal", "session_replace"):
            result |= dict(expected_session_uid=self.committed["uid"],
                           expected_session_lease_expires_at=self.expires.isoformat(),
                           expected_fence=self.committed["fence"],
                           proposed_session_uid=str(self.replacement),
                           proposed_fence={"authority_epoch": 1, "counter": current_counter + 1})
        elif self.committed is not None:
            result |= dict(result_session_uid=self.committed["uid"], result_fence=self.committed["fence"],
                           result_lease_expires_at=self.expires.isoformat())
        return self._reply(**result)

    @staticmethod
    def _reply(**fields):
        return RuntimeTransportResponse(200, json.dumps(fields).encode())


class RuntimeClientSessionTests(unittest.IsolatedAsyncioTestCase):
    """An uncertain signed mutation is never repeated to settle its result."""

    def setUp(self):
        scope = RuntimeJournalBinding(uuid4(), 1, "synthetic-audience", RuntimeBinding(*(uuid4() for _ in range(5))),
                                      None)
        self.journal = _Journal(RuntimeJournalState(1, 1, scope, RuntimeAttemptPhase.ENROLLMENT_INCOMPLETE))
        self.transport = _Transport(self.journal)
        self.client = RuntimeClientSessions(
            origin=ORIGIN, scope=scope, machine_fingerprint="1" * 64, journal=self.journal,
            transport=self.transport, encoder=_Codec(),
        )

    async def test_recovery_reuses_original_attempt_not_signed_mutation(self):
        with self.assertRaises(RuntimeTransportUnconfirmedError):
            await self.client.create(deadline=10)
        before = self.journal.state
        self.assertIs(before.phase, RuntimeAttemptPhase.CREATE_UNCERTAIN)
        with self.assertRaises(RuntimeJournalHeldError):
            await self.client.create(deadline=10)
        result = await self.client.recover(deadline=10)
        self.assertEqual(result.confirmed_execution, before.pending_execution)
        self.assertIs(result.phase, RuntimeAttemptPhase.SESSION_CONFIRMED)
        self.assertEqual(result.original, await self.client.inspect(deadline=10))
        self.assertEqual(result.original.original_lease_expires_at, self.transport.expires)
        self.assertEqual(self.transport.writes, 1)

    async def test_mismatched_challenge_does_not_submit_or_forget_prepared_attempt(self):
        self.transport.wrong_echo = True
        with self.assertRaises(RuntimeClientProtocolError):
            await self.client.create(deadline=10)
        self.assertIs(self.journal.state.phase, RuntimeAttemptPhase.CREATE_PREPARED)
        self.assertEqual(self.transport.writes, 0)

    async def test_replacement_waits_for_approval_and_recovers_without_replay(self):
        self.transport.lose = False
        original = await self.client.create(deadline=10)
        await self.client.prepare_replacement(deadline=10)
        self.assertEqual(self.journal.state.confirmed_execution, original.confirmed_execution)
        self.assertIs(self.journal.state.phase, RuntimeAttemptPhase.REPLACEMENT_AWAITING_OWNER)
        with self.assertRaises(RuntimeClientProtocolError):
            await self.client.activate_replacement(deadline=10)
        self.assertEqual(self.transport.writes, 1)
        self.assertEqual(self.journal.state.original, original.original)

        self.transport.owner_approved, self.transport.lose = True, True
        with self.assertRaises(RuntimeTransportUnconfirmedError):
            await self.client.activate_replacement(deadline=10)
        with self.assertRaises(RuntimeJournalHeldError):
            await self.client.activate_replacement(deadline=10)
        result = await self.client.recover(deadline=10)
        self.assertEqual(result.original.session_uid, self.transport.replacement)
        self.assertEqual(result.original.fence_counter, 2)
        self.assertEqual(self.transport.writes, 2)

    async def test_missing_journal_does_not_contact_runtime(self):
        self.journal.state = None
        with self.assertRaises(RuntimeJournalHeldError):
            await self.client.create(deadline=10)
        self.assertEqual(self.transport.writes, 0)
