"""Exercise the actual Windows pulse composition with fake journal and wire I/O."""

from datetime import UTC, datetime, timedelta
import unittest
from unittest.mock import patch
from uuid import uuid4

from src.backend.domain.errors.runtime_client import RuntimePresenceRateLimitedError, RuntimeTransportUnconfirmedError
from src.backend.domain.runtime_client_attempt import (
    OriginalExecution, RuntimeAttemptPhase, RuntimeExecutionAttempt, RuntimeJournalBinding, RuntimeJournalState,
)
from src.backend.domain.runtime_session import RuntimeBinding, SessionMode
from src.backend.infrastructure.adapters.windows import runtime_connector
from src.backend.infrastructure.database.repositories.runtime_observations import merge_observation
from src.backend.services import runtime_heartbeat_client
from tests.test_runtime_client_sessions import ORIGIN, _Codec, _Journal
from tests.test_runtime_heartbeat_client import _Wire, sample


class FakeClock:
    """Advance one deterministic monotonic clock without blocking."""

    def __init__(self):
        self.now = 0

    def read(self):
        return self.now


class DelayedJournal(_Journal):
    """Delay only the next read and record the carried deadline."""

    def __init__(self, state, clock):
        super().__init__(state)
        self.clock = clock
        self.next_delay = 0
        self.deadlines = []

    async def load(self, binding, *, deadline):
        self.deadlines.append(deadline)
        self.clock.now += self.next_delay
        self.next_delay = 0
        return await super().load(binding, deadline=deadline)


class RecordingWire(_Wire):
    """Record path and deadline while faking transport, not Connector behavior."""

    def __init__(self, clock, measured_at):
        super().__init__()
        self.lose_issue = False
        self.clock, self.measured_at = clock, measured_at
        self.calls = []

    async def send(self, request, *, deadline):
        self.calls.append((request.target.removeprefix(ORIGIN), deadline))
        self.now = self.measured_at + timedelta(seconds=self.clock.now)
        return await super().send(request, deadline=deadline)

    async def close(self, *, deadline):
        pass


class WindowsBoundPulseAgeTests(unittest.IsolatedAsyncioTestCase):
    """Keep first-signature freshness tied to the original measured samples."""

    def fixture(self, *, wire_delay=0):
        clock = FakeClock()
        measured_at = datetime(2026, 12, 3, tzinfo=UTC)
        scope = RuntimeJournalBinding(uuid4(), 1, "synthetic", RuntimeBinding(*(uuid4() for _ in range(5))), uuid4())
        execution = RuntimeExecutionAttempt(uuid4(), SessionMode.CREATE, b"c"*32)
        original = OriginalExecution(uuid4(), execution.uid, 1, 1, measured_at,
                                     measured_at + timedelta(seconds=60))
        journal = DelayedJournal(RuntimeJournalState(1, 1, scope, RuntimeAttemptPhase.SESSION_CONFIRMED,
            original=original, confirmed_execution=execution, current_lease_expires_at=original.original_lease_expires_at), clock)
        wire = RecordingWire(clock, measured_at)
        open_deadlines = []

        async def open_wire(deadline):
            open_deadlines.append(deadline)
            clock.now += wire_delay
            return wire

        pulse = runtime_connector.WindowsBoundPulse(scope=scope, origin=ORIGIN, machine_fingerprint="d"*64,
                                                     journal=journal, open_wire=open_wire)
        pulse._inspected = True  # Exercise the previously inspected wire-reopen path.
        self.enterContext(patch.object(runtime_heartbeat_client, "monotonic", clock.read))
        self.enterContext(patch.object(runtime_connector, "RuntimeRequestPreparation", return_value=_Codec()))
        self.enterContext(patch.object(runtime_connector, "monotonic", clock.read))
        return pulse, journal, wire, open_deadlines, measured_at

    async def test_wire_reopen_does_not_extend_an_original_sample(self):
        pulse, journal, wire, opens, measured_at = self.fixture(wire_delay=4)
        obs = sample(await pulse.next_envelope(deadline=5))
        with self.assertRaises(RuntimeTransportUnconfirmedError):
            await pulse.send(obs, deadline=5)
        self.assertEqual(journal.deadlines, [5, 5, 5])
        self.assertEqual(opens, [5])
        self.assertEqual(wire.calls, [("/runtime/v1/challenges",5), ("/runtime/v1/heartbeats",5)])
        self.assertEqual(wire.signed_observation, obs.with_elapsed_age(4000))
        projection, _ = merge_observation(None, wire.signed_observation, now=wire.now,
                                           lease=wire.now + timedelta(seconds=60))
        self.assertEqual(datetime.fromisoformat(projection["context_availability"]["valid_until"]),
                         measured_at + timedelta(seconds=30))

    async def test_delayed_journal_read_preserves_each_dimensions_age(self):
        pulse, journal, wire, opens, measured_at = self.fixture()
        pulse._wire = wire
        obs = sample(await pulse.next_envelope(deadline=5))
        obs = obs.model_copy(update={
            "context_availability": obs.context_availability.model_copy(update={"age_ms":7000}),
            "operational_state": obs.operational_state.model_copy(update={"age_ms":28000}),
        })
        journal.next_delay = 3
        with self.assertRaises(RuntimeTransportUnconfirmedError):
            await pulse.send(obs, deadline=5)
        self.assertEqual(opens, [])
        self.assertEqual(journal.deadlines, [5, 5, 5])
        self.assertTrue(all(deadline == 5 for _, deadline in wire.calls))
        sent = wire.signed_observation
        self.assertEqual((sent.connector_health.age_ms, sent.context_availability.age_ms,
                          sent.operational_state.age_ms), (3000, 10000, 30000))
        self.assertEqual(sent, obs.with_elapsed_age(3000))
        projection, _ = merge_observation(None, sent, now=wire.now, lease=wire.now + timedelta(seconds=60))
        self.assertEqual(datetime.fromisoformat(projection["context_availability"]["valid_until"]),
                         measured_at + timedelta(seconds=23))

    async def test_pending_exact_issuance_and_recovery_only_do_not_replay_or_refresh(self):
        pulse, journal, wire, opens, _ = self.fixture(wire_delay=1)
        obs = sample(await pulse.next_envelope(deadline=5))
        wire.issue_denials = [b'{"code":"presence_rate_limited"}']
        with self.assertRaises(RuntimePresenceRateLimitedError):
            await pulse.send(obs, deadline=5)
        journal.next_delay = 1
        with self.assertRaises(RuntimeTransportUnconfirmedError):
            await pulse.send(sample(1), deadline=9)
        self.assertEqual(wire.issuance[0], wire.issuance[1])
        self.assertEqual(wire.signed_observation, obs.with_elapsed_age(None))
        before = len(wire.calls)
        await pulse.send(sample(1), deadline=12)
        self.assertEqual(wire.calls[before:], [("/runtime/v1/challenges",12), ("/runtime/v1/heartbeats/recover",12)])
        self.assertEqual(opens, [5,12])
        self.assertEqual(wire.writes, 1)
        self.assertEqual(journal.state.heartbeat_sequence, 1)
        self.assertIsNone(journal.state.pending_heartbeat)
