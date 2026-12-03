"""Exercise the disposable capacity driver without real networking."""

from datetime import UTC, datetime, timedelta
import socket
from threading import Event, Thread
from time import monotonic
from unittest.mock import MagicMock, patch
from uuid import uuid4
import unittest

from tests.runtime_wire.bounds import OwnedSockets, bounded_cleanup, remaining, run_lanes
from tests.runtime_wire.capacity import FixtureIncompleteResponse, FixturePresenceLimited, SyntheticPulse, drive_lane, exact_issuance, safe_fixture_error


class CapacityDriverTests(unittest.TestCase):
    def test_empty_edge_success_is_unconfirmed_and_never_replayed(self):
        client = SyntheticPulse.__new__(SyntheticPulse)
        client.connection, client.owned, client.reused_requests = MagicMock(), None, 0
        response = client.connection.getresponse.return_value.__enter__.return_value
        response.status, response.read.return_value = 200, b""
        with self.assertRaises(FixtureIncompleteResponse):
            client.post("/runtime/v1/challenges", {"purpose":"heartbeat"})
        self.assertEqual(client.connection.request.call_count, 1)
        client.connection.close.assert_called_once()

    def test_public_error_diagnostics_never_echo_unrecognized_response_data(self):
        self.assertEqual(safe_fixture_error(b'{"code":"presence_admission_unavailable"}'),
                         "presence_admission_unavailable")
        self.assertEqual(safe_fixture_error(b"Request unavailable."),"edge_generated")
        for raw in (b'{"code":"fixture_secret"}',b'{"code":["fixture_secret"]}',
                    b'{"code":"runtime_storage_unconfirmed","body":"fixture_secret"}',b'invalid',b'*'*513):
            self.assertEqual(safe_fixture_error(raw),"unclassified")

    def test_rate_limited_descriptor_can_succeed_after_five_attempts(self):
        now = 0.0
        attempts = []

        def send(remaining):
            attempts.append(remaining)
            if len(attempts) < 7:
                raise FixturePresenceLimited()
            return "same intent accepted"

        def sleep(delay):
            nonlocal now
            now += delay

        self.assertEqual(exact_issuance(send,5,delay=.25,denied=lambda:None,
                                       clock=lambda:now,pause=sleep),"same intent accepted")
        self.assertEqual(attempts,[5,4.75,4.5,4.25,4,3.75,3.5])

    def test_denial_stops_at_original_deadline_and_hard_attempt_bound(self):
        def run(deadline):
            now = 0.0
            attempts = []

            def send(remaining):
                attempts.append(remaining)
                raise FixturePresenceLimited()

            def sleep(delay):
                nonlocal now
                now += delay

            with self.assertRaises(FixturePresenceLimited):
                exact_issuance(send,deadline,delay=.25,denied=lambda:None,clock=lambda:now,pause=sleep)
            return attempts

        self.assertEqual(run(1),[1,.75,.5,.25])
        self.assertEqual(len(run(100)),37)

    def test_slow_tail_does_not_block_another_lanes_next_tick(self):
        stop, begun, release, head_next = Event(),Event(),Event(),Event()
        tail_rounds = []
        head_rounds = []

        def tail(index,_late):
            tail_rounds.append(index)
            if index == 0:
                begun.set()
                if not release.wait(2):
                    raise AssertionError("Head did not reach its next tick")

        def head(index,_late):
            head_rounds.append(index)
            if index == 1:
                head_next.set()

        # Fake finite deadlines are already due; the gated tail deliberately
        # remains in flight while the head executes its next scheduled tick.
        slow = Thread(target=drive_lane,args=(tail,0,14.85,2,stop),kwargs={"clock":lambda:50})
        quick = Thread(target=drive_lane,args=(head,0,0,2,stop),kwargs={"clock":lambda:50})
        slow.start()
        try:
            self.assertTrue(begun.wait(1))
            quick.start()
            self.assertTrue(head_next.wait(1))
            self.assertEqual(tail_rounds,[0])
        finally:
            release.set()
            slow.join(2)
            if quick.ident is not None:
                quick.join(2)
        self.assertEqual(head_rounds,[0,1])
        self.assertEqual(tail_rounds,[0,1])


    def test_never_start_a_missed_or_exact_cutoff_tick(self):
        for now in (120, 120.01):
            with self.subTest(now=now):
                pulses, stop = [], Event()
                with self.assertRaisesRegex(TimeoutError, "missed the measurement window"):
                    drive_lane(lambda *args: pulses.append(args), 0, 14.85, 8, stop,
                               clock=lambda: now, cutoff=120)
                self.assertEqual(pulses, [])
                self.assertTrue(stop.is_set())

    def test_last_started_pipeline_can_finish_inside_drain(self):
        now = 119.85
        issued, signed = [], []
        client = SyntheticPulse.__new__(SyntheticPulse)
        client.stage = "not_started"
        client.sequence, client.latencies, client.recoveries = 0, [], 0
        client.observer = str(uuid4())
        client.facts = {"session_uid": str(uuid4())}
        client.parent = lambda: {
            "proposed_sequence": 1, "intent_uid": str(uuid4()), "sample_uid": str(uuid4()),
        }
        accepted = datetime.now(UTC)
        receipt = {"accepted_at": accepted.isoformat(),
                   "current_lease_expires_at": (accepted+timedelta(seconds=60)).isoformat(),
                   "sequence": 1, "session_uid": client.facts["session_uid"]}

        def issue(descriptor, *, deadline):
            nonlocal now
            issued.append(deadline)
            now += .05
            return {"status": "issued", "intent_uid": descriptor["intent_uid"], "challenge_uid": str(uuid4())}

        def post(path, _body, _proof, *, timeout):
            nonlocal now
            signed.append(timeout)
            if timeout < .05:
                raise TimeoutError("Fake transport cutoff")
            now += .05
            return receipt if path.endswith("/heartbeats") else {"outcome":"accepted","receipt":receipt}

        client.issue_presence, client.post = issue, post
        with patch("tests.runtime_wire.capacity.monotonic", side_effect=lambda: now):
            client.pulse(True, hard_deadline=140)
        self.assertAlmostEqual(now, 120.05)
        self.assertEqual(issued, [124.85,128.85])
        self.assertEqual(signed, [8,8])
        self.assertAlmostEqual(client.latencies[0], .10)
        self.assertEqual(client.recoveries, 1)

    def test_per_stage_budget_remains_below_outer_drain(self):
        sent = []
        with self.assertRaises(TimeoutError):
            exact_issuance(lambda timeout: sent.append(timeout), 124.85, delay=.25,
                           denied=lambda: None, clock=lambda: 125)
        self.assertEqual(sent, [])
        self.assertLess(remaining(140,8,clock=lambda:139.5),8)

    def test_lane_failure_cancels_only_owned_socket_and_preserves_cause(self):
        owned, stop, blocked = OwnedSockets(), Event(), Event()
        left, right = socket.socketpair()
        safe_left, safe_right = socket.socketpair()
        error = RuntimeError("lane witness")
        with left, right, safe_left, safe_right:
            owned.replace("fixture",left)
            def read():
                blocked.set()
                try:
                    left.recv(1)
                except OSError:
                    pass

            def fail():
                if not blocked.wait(1):
                    raise TimeoutError("Fake lane did not start")
                raise error

            outcome, unfinished = run_lanes([read,fail],monotonic()+2,stop,owned.cancel)
            self.assertIs(outcome,error)
            self.assertEqual(unfinished,0)
            self.assertTrue(stop.is_set())
            safe_right.sendall(b"x")
            self.assertEqual(safe_left.recv(1),b"x")

    def test_drain_timeout_cancels_and_counts_unfinished_lanes(self):
        finish, stop, cancelled = Event(), Event(), Event()
        try:
            error, unfinished = run_lanes([lambda: finish.wait(2)],monotonic()+.35,stop,cancelled.set)
            self.assertIsInstance(error,TimeoutError)
            self.assertEqual(unfinished,1)
            self.assertTrue(cancelled.is_set())
        finally:
            finish.set()

    def test_cleanup_only_reports_verified_completion_within_budget(self):
        finish = Event()
        try:
            with self.assertRaisesRegex(TimeoutError,"cleanup unconfirmed"):
                bounded_cleanup(lambda: finish.wait(2),monotonic()+.04)
        finally:
            finish.set()
        def fail():
            raise RuntimeError("unverified fixture")
        with self.assertRaisesRegex(RuntimeError,"cleanup unconfirmed") as caught:
            bounded_cleanup(fail,monotonic()+1)
        self.assertEqual(str(caught.exception.__cause__),"unverified fixture")
        self.assertIsNone(bounded_cleanup(lambda:None,monotonic()+1))
