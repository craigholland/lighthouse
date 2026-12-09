"""Exercise disposable runner failure reports without starting their fixtures."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import psycopg

from tools import verify_claude_round_trip as claude
from tools import verify_codex_round_trip as codex


class RunnerFailureReportingTests(unittest.TestCase):
    def test_claude_reports_fixed_fixture_label(self):
        label = "Disposable fixture preflight failed"
        with TemporaryDirectory() as temp:
            artifacts = Path(temp) / "evidence"
            argv = [
                "verify_claude_round_trip", "--artifacts", str(artifacts),
                "--native-enrollment-exe", "fixture", "--codex-executable", "fixture",
                "--codex-home", "fixture", "--model", "fixture", "--max-budget-usd", "0.1",
            ]
            with (patch.object(claude.sys, "argv", argv),
                  patch.object(claude.sys, "platform", "win32"),
                  patch.dict(claude.os.environ, {claude._API_ENV: "synthetic"}),
                  patch.object(claude.f, "_require_ports", side_effect=RuntimeError(label)),
                  self.assertRaises(SystemExit) as failure):
                claude.main()
            self.assertEqual(str(failure.exception), "Disposable Claude acceptance did not complete; inspect scoped evidence")
            self.assertEqual(json.loads((artifacts / "result.json").read_text(encoding="utf-8")), {
                "stage": "preflight", "error_type": "RuntimeError", "detail": label,
            })

    def test_codex_reports_database_exception_type_without_raw_detail(self):
        with TemporaryDirectory() as temp:
            artifacts = Path(temp) / "evidence"
            argv = [
                "verify_codex_round_trip", "--artifacts", str(artifacts),
                "--native-enrollment-exe", "fixture", "--codex-executable", "fixture",
                "--codex-home", "fixture",
            ]
            stdout = StringIO()
            with (patch.object(codex.sys, "argv", argv),
                  patch.object(codex.sys, "platform", "win32"),
                  patch.object(codex, "_require_ports", return_value=18099),
                  patch.object(codex, "_wsl_hold", side_effect=psycopg.OperationalError("synthetic private detail")),
                  redirect_stdout(stdout),
                  self.assertRaises(SystemExit) as failure):
                codex.main()
            self.assertEqual(str(failure.exception), "OperationalError")
            self.assertEqual((artifacts / "result.txt").read_text(encoding="utf-8"), "OperationalError\n")
            self.assertEqual(stdout.getvalue(), "Disposable Node HTTP loopback: 18099\n")
