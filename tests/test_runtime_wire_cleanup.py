"""Verify independent disposable cleanup evidence using controlled I/O only."""

from argparse import Namespace
from contextlib import redirect_stdout
from io import StringIO
import socket
import subprocess
import unittest
from unittest.mock import Mock, patch

from tests.runtime_wire.bounds import check_cleanup_steps
from tests.runtime_wire.run import Stack, run_bounded_capacity


def fixture_stack():
    stack = Stack.__new__(Stack)
    stack.postgres,stack.backend,stack.caddy = "pg","api","edge"
    stack.storage,stack.proxy,stack.edge = "storage","proxy","ingress"
    stack.port,stack.wsl = 55751,("wsl","-d","fixture","--")
    stack.cleanup_deadline = float("inf")
    stack.docker = Mock(return_value=Namespace(stdout=""))
    return stack


class CleanupEvidenceTests(unittest.TestCase):
    def test_indeterminate_probe_and_failed_listing_do_not_skip_firewall(self):
        stack = fixture_stack()
        stack.docker.side_effect = [subprocess.CalledProcessError(1,"docker"),Namespace(stdout="")]
        with patch("tests.runtime_wire.run.subprocess.check_output",side_effect=['{"ports":[]}','']), \
             patch("tests.runtime_wire.run.socket.socket") as transport, \
             patch("tests.runtime_wire.run.firewall_scope",return_value="same") as firewall:
            transport.return_value.__enter__.return_value.connect_ex.return_value = 10035
            results = check_cleanup_steps(stack.teardown_checks("same"),float("inf"),lambda *_:None)
        firewall.assert_called_once()
        self.assertEqual(results,{"docker_containers":"unconfirmed_check","docker_networks":"absent",
                                  "windows_listener":"absent","wsl_listener":"absent",
                                  "loopback_probe":"indeterminate","firewall":"matched"})

    def test_malformed_windows_and_failed_wsl_inventory_are_not_empty(self):
        stack = fixture_stack()
        with patch("tests.runtime_wire.run.subprocess.check_output",side_effect=[
                "",subprocess.CalledProcessError(1,"ss")]):
            checks = dict(stack.teardown_checks("same"))
            results = check_cleanup_steps(
                ((name,checks[name]) for name in ("windows_listener","wsl_listener")),
                float("inf"),lambda *_:None)
        self.assertEqual(set(results.values()),{"unconfirmed_check"})

    def test_exact_listener_presence_from_each_inventory(self):
        stack = fixture_stack()
        with patch("tests.runtime_wire.run.subprocess.check_output",
                   side_effect=['{"ports":[55751]}','LISTEN 0 32 127.0.0.1:55751 0.0.0.0:*']):
            self.assertEqual(stack._windows_listener(),"present")
            self.assertEqual(stack._wsl_listener(),"present")

    def test_missing_or_changed_firewall_baseline_is_explicit(self):
        stack = fixture_stack()
        with patch("tests.runtime_wire.run.firewall_scope",return_value="now"):
            self.assertEqual(stack._firewall_comparison(None),"missing_baseline")
            self.assertEqual(stack._firewall_comparison("before"),"changed")

    def test_exhausted_budget_marks_remaining_checks_without_running_them(self):
        check = Mock(return_value="absent")
        report = Mock()
        times = iter((1,3,4))
        result = check_cleanup_steps((("first",check),("second",check),("third",check)),2,
                                     report,clock=lambda:next(times))
        self.assertEqual(result,{"first":"absent","second":"unconfirmed_budget","third":"unconfirmed_budget"})
        check.assert_called_once()
        self.assertEqual(report.call_count,3)

    def test_main_preserves_primary_measurement_failure_despite_cleanup_failure(self):
        failure = AssertionError("original measurement failure")
        stack = fixture_stack()
        stack.phase_deadline = float("inf")
        stack.hold_fixture_vm = Mock()
        stack.await_fixture_vm = Mock()
        stack.translate_paths = Mock()
        stack.start = Mock()
        stack.teardown_checks = lambda _before: (("inventory",lambda:"present"),)
        stack.close_fixture_vm_hold = Mock()
        stack.cleanup_windows = Mock()
        with patch("tests.runtime_wire.run.Stack",return_value=stack), \
             patch("tests.runtime_wire.run.prepare_stack"), \
             patch("tests.runtime_wire.capacity.capacity",side_effect=failure), \
             redirect_stdout(StringIO()) as output:
            with self.assertRaises(AssertionError) as raised:
                run_bounded_capacity(Namespace(capacity=100,capacity_seconds=120,capacity_starts="phased",
                                               capacity_reuse_tls=True,capacity_diagnostic=True,deps=None),"before")
        self.assertIs(raised.exception,failure)
        self.assertIn("cleanup remained unconfirmed",failure.__notes__[0])
        self.assertIn('"check": "tls_workspace", "result": "absent"',output.getvalue())
        stack.cleanup_windows.assert_called_once()
        stack.close_fixture_vm_hold.assert_called_once()
