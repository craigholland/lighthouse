"""Exercise the disposable capacity driver without real networking."""

from threading import Event, Thread
import unittest

from tests.runtime_wire.capacity import FixturePresenceLimited, drive_lane, exact_issuance, safe_fixture_error


class CapacityDriverTests(unittest.TestCase):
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
