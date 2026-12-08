"""Mocked tests for cleanup in the disposable Codex round-trip fixture."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from subprocess import CompletedProcess
import unittest
from unittest.mock import patch

from tools.round_trip_fixture import _container


class ContainerCleanupTests(unittest.TestCase):
    """Distinguish an operation failure from a Docker teardown failure."""

    def setUp(self):
        self.docker = self.enterContext(patch("tools.round_trip_fixture.subprocess.run"))
        self.docker.side_effect = [
            CompletedProcess([], 0, stdout="fixture-id"),
            CompletedProcess([], 0, stdout="127.0.0.1:55555"),
            CompletedProcess([], 1, stderr="diagnostic must not be printed"),
        ]

    def test_cleanup_failure_does_not_mask_operation_error(self):
        operation = RuntimeError("original fixture failure")
        stderr = StringIO()
        with redirect_stderr(stderr), self.assertRaises(RuntimeError) as caught:
            with _container("test", "fixture", 5432, "image", [], {}):
                raise operation
        self.assertIs(caught.exception, operation)
        self.assertEqual(stderr.getvalue(), "Docker cleanup failed for fixture: Disposable Docker command failed: stop\n")
        self.assertEqual(self.docker.call_count, 3)

    def test_cleanup_only_failure_is_reported_as_failure(self):
        with self.assertRaisesRegex(RuntimeError, "^Disposable Docker command failed: stop$"):
            with _container("test", "fixture", 5432, "image", [], {}) as port:
                self.assertEqual(port, 55555)
        self.assertEqual(self.docker.call_count, 3)


    def test_cleanup_waits_for_exact_named_container_to_disappear(self):
        self.docker.side_effect = [
            CompletedProcess([], 0, stdout=value)
            for value in ("fixture-id", "127.0.0.1:55555", "", "removing-id", "")
        ]
        out = StringIO()
        with (redirect_stdout(out),
              patch("tools.round_trip_fixture.time.monotonic", side_effect=[0, 0, 0, 0.25]),
              patch("tools.round_trip_fixture.time.sleep") as sleep):
            with _container("test", "fixture.name", 5432, "image", [], {}):
                pass
        sleep.assert_called_once_with(0.25)
        probes = self.docker.call_args_list[3:]
        self.assertEqual([call.args[0][-4:] for call in probes],
                         [["ps", "-aq", "--filter", r"name=^/fixture\.name$"]] * 2)
        self.assertEqual([call.kwargs["timeout"] for call in probes], [5, 4.75])
        self.assertEqual(out.getvalue(), "Removed disposable container fixture.name\n")

    def test_cleanup_fails_if_container_remains_after_deadline(self):
        self.docker.side_effect = [
            CompletedProcess([], 0, stdout=value)
            for value in ("fixture-id", "127.0.0.1:55555", "", "remaining-id")
        ]
        with (patch("tools.round_trip_fixture.time.monotonic", side_effect=[0, 4.75, 4.75, 5]),
              patch("tools.round_trip_fixture.time.sleep") as sleep,
              self.assertRaisesRegex(RuntimeError, "^Disposable container removal could not be confirmed$")):
            with _container("test", "fixture", 5432, "image", [], {}):
                pass
        sleep.assert_called_once_with(0.25)
        self.assertEqual(self.docker.call_count, 4)
        self.assertEqual(self.docker.call_args.kwargs["timeout"], 0.25)
