"""Verify WSL capacity startup with fake subprocesses and no fixture allocation."""

from argparse import Namespace
from contextlib import ExitStack, redirect_stdout
from io import StringIO
from pathlib import Path
import subprocess
import unittest
from unittest.mock import Mock, patch
from uuid import UUID

from tests.runtime_wire import run
from tests.runtime_wire.bounds import remaining


BOOT = "a6735648-a160-41ee-bc74-b9bf6ebb2361"


def options(*, capacity=100, deps=Path("fake-deps")):
    return Namespace(python_image="fake", native_helper=False, journaled_client=False,
                     distribution="fake", capacity=capacity, capacity_diagnostic=True,
                     capacity_seconds=120, capacity_certificates="shared",
                     capacity_starts="phased", capacity_reuse_tls=True, deps=deps)


class FixtureStartupTests(unittest.TestCase):
    def test_capacity_constructor_does_no_wsl_io(self):
        with patch.object(run.subprocess, "check_output") as read, \
             patch.object(run.subprocess, "Popen") as spawn:
            run.Stack(ExitStack(), Path("workspace"), options())
        read.assert_not_called()
        spawn.assert_not_called()

    def test_non_capacity_translates_all_mounts_in_original_order(self):
        args = options(capacity=None)
        with patch.object(run.subprocess, "check_output", side_effect=["/deps", "/root", "/repo", "/source"]) as read:
            stack = run.Stack(ExitStack(), Path("workspace"), args)
        expected = [args.deps, stack.workspace, run.CHECKOUT, run.SOURCE]
        self.assertEqual([call.args[0][-1] for call in read.call_args_list],
                         [p.resolve().as_posix() for p in expected])
        self.assertTrue(all(call.kwargs["timeout"] == 10 for call in read.call_args_list))
        self.assertEqual((stack.deps, stack.root, stack.checkout, stack.source),
                         ("/deps", "/root", "/repo", "/source"))

    def test_initial_readiness_accepts_13_seconds_and_caps_later_reads(self):
        clock = Mock(return_value=100)
        hold = Mock()
        hold.poll.return_value = None
        with patch.object(run, "monotonic", clock), \
             patch.object(run, "remaining", side_effect=lambda d, c: remaining(d, c, clock=clock)), \
             patch.object(run.subprocess, "check_output") as read:
            stack = run.Stack(ExitStack(), Path("workspace"), options())

            def delayed_boot(_command, *, text, timeout):
                self.assertGreater(timeout, 13)
                self.assertTrue(text)
                clock.return_value += 13
                return BOOT

            read.side_effect = delayed_boot
            self.assertEqual(stack.setup_deadline, 220)
            self.assertEqual(stack.await_fixture_vm(hold), UUID(BOOT))
            self.assertEqual(read.call_args.kwargs["timeout"], 30)
            self.assertEqual(clock.return_value, 113)
            self.assertEqual(hold.poll.call_count, 2)

            read.side_effect = None
            read.return_value = BOOT
            clock.return_value = 204
            stack.await_fixture_vm(hold)
            self.assertEqual(read.call_args.kwargs["timeout"], 16)
            stack.check_fixture_vm(hold, deadline=219)
            self.assertEqual(read.call_args.kwargs["timeout"], 10)
            stack.lex(Path("one"))
            self.assertEqual(read.call_args.kwargs["timeout"], 10)
            clock.return_value = 216
            stack.check_fixture_vm(hold, deadline=219)
            self.assertEqual(read.call_args.kwargs["timeout"], 3)
            stack.lex(Path("one"))
            self.assertEqual(read.call_args.kwargs["timeout"], 4)
            clock.return_value = 220
            before = read.call_count
            with self.assertRaises(TimeoutError):
                stack.await_fixture_vm(hold)
            self.assertEqual(read.call_count, before)

    def test_hold_must_be_alive_before_and_after_initial_readiness(self):
        stack = run.Stack(ExitStack(), Path("workspace"), options())
        for outcomes, expected_reads in (((1,), 0), ((None, 1), 1)):
            with self.subTest(outcomes=outcomes):
                hold = Mock()
                hold.poll.side_effect = outcomes
                with patch.object(run.subprocess, "check_output", return_value=BOOT) as read:
                    with self.assertRaisesRegex(RuntimeError, "hold exited"):
                        stack.await_fixture_vm(hold)
                self.assertEqual(read.call_count, expected_reads)

    def test_hold_and_readiness_precede_all_translations_and_fixture_start(self):
        events = []
        hold = Mock()
        hold.poll.side_effect = lambda: events.append("poll")
        hold.stdin.close.side_effect = lambda: events.append("close-hold")

        def command(args, **_kwargs):
            op = args[4]
            events.append(op)
            return BOOT if op == "cat" else "/translated"

        def spawn(*_args, **_kwargs):
            events.append("hold")
            return hold

        def prepare(stack, **_kwargs):
            self.assertEqual((stack.deps, stack.root, stack.checkout, stack.source), ("/translated",) * 4)
            events.append("prepare")

        with patch.object(run.subprocess, "Popen", side_effect=spawn), \
             patch.object(run.subprocess, "check_output", side_effect=command), \
             patch.object(run, "prepare_stack", side_effect=prepare), \
             patch.object(run.Stack, "start", side_effect=lambda: events.append("start")), \
             patch.object(run.Stack, "teardown_checks", return_value=()), \
             patch("tests.runtime_wire.capacity.capacity", side_effect=lambda *_a, **_k: events.append("capacity")), \
             redirect_stdout(StringIO()) as out:
            run.run_bounded_capacity(options(), "same")
        self.assertEqual(events, ["hold", "poll", "cat", "poll", "wslpath", "wslpath", "wslpath",
                                  "wslpath", "prepare", "start", "capacity", "close-hold"])
        hold.wait.assert_called_once()
        self.assertIn('"check": "tls_workspace", "result": "absent"', out.getvalue())

    def test_readiness_and_first_translation_failure_prevent_allocation_and_cleanup_hold(self):
        for stage in ("cat", "wslpath"):
            with self.subTest(stage=stage):
                failure = subprocess.TimeoutExpired(stage, 30 if stage == "cat" else 10)
                hold = Mock()
                hold.poll.return_value = None
                calls = []

                def command(args, **_kwargs):
                    calls.append(args[4])
                    if args[4] == stage:
                        raise failure
                    return BOOT

                if stage == "wslpath":
                    hold.stdin.close.side_effect = OSError("simulated hold cleanup failure")
                with patch.object(run.subprocess, "Popen", return_value=hold) as spawn, \
                     patch.object(run.subprocess, "check_output", side_effect=command), \
                     patch.object(run, "prepare_stack") as prepare, \
                     patch.object(run.Stack, "start") as start, \
                     patch.object(run.Stack, "teardown_checks") as inventories, \
                     patch.object(run, "firewall_scope", return_value="same") as firewall, \
                     redirect_stdout(StringIO()) as out:
                    with self.assertRaises(subprocess.TimeoutExpired) as raised:
                        run.run_bounded_capacity(options(), "same")
                self.assertIs(raised.exception, failure)
                spawn.assert_called_once()
                self.assertEqual(calls, ["cat"] if stage == "cat" else ["cat", "wslpath"])
                prepare.assert_not_called()
                start.assert_not_called()
                inventories.assert_not_called()
                firewall.assert_called_once()
                hold.stdin.close.assert_called_once()
                self.assertIn('"check": "docker_containers", "result": "not_allocated"', out.getvalue())
                self.assertIn('"check": "windows_cng_and_leaves", "result": "not_allocated"', out.getvalue())
                self.assertIn('"check": "tls_workspace", "result": "absent"', out.getvalue())
                if stage == "cat":
                    self.assertIn("boot-ID readiness failed", failure.__notes__[0])
                    self.assertIn('"check": "wsl_fixture_hold", "result": "verified"', out.getvalue())
                else:
                    self.assertIn("path translation failed: dependencies", failure.__notes__[0])
                    self.assertIn("cleanup remained unconfirmed", failure.__notes__[1])
                    self.assertIn('"check": "wsl_fixture_hold", "result": "unconfirmed_io"', out.getvalue())
