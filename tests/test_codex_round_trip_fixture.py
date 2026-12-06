"""Mocked tests for cleanup in the disposable Codex round-trip fixture."""

from contextlib import redirect_stderr
from io import StringIO
from subprocess import CompletedProcess
import unittest
from unittest.mock import patch

from tools.verify_codex_round_trip import _container


class ContainerCleanupTests(unittest.TestCase):
    """Distinguish an operation failure from a Docker teardown failure."""

    def setUp(self):
        self.docker = self.enterContext(patch("tools.verify_codex_round_trip.subprocess.run"))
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
