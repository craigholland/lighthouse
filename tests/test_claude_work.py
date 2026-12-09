"""Check the opt-in Claude host-work boundary without a provider or Node."""

import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from src.backend.infrastructure.adapters import claude_runtime, claude_work, workspace_check


class ClaudeWorkTests(unittest.IsolatedAsyncioTestCase):
    """Exercise workspace gating, fixed subprocess arguments and SDK options."""

    async def asyncSetUp(self):
        """Create a disposable two-file boundary for one current turn."""
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.source = self.workspace / "source.py"
        self.source.write_text("# fixture\n", encoding="utf-8")
        self.other = self.root / "outside.py"
        self.other.write_text("# canary\n", encoding="utf-8")
        cmd = ("import os; print(int('ANTHROPIC_API_KEY' in os.environ "
               "or 'LIGHTHOUSE_RUNTIME_SESSION' in os.environ)); print('x' * 25000)")
        self.fixed = (sys.executable, "-B", "-c", cmd)
        self.work = claude_work.ClaudeWork(self.workspace, workspace_check.WorkConfiguration(self.fixed, 5))

    async def test_native_gate_tracks_only_allowed_tools(self):
        """Reject closed, outside and nonmatching native calls independently of preapproval."""
        async def decision(path, uid="id", name="Read"):
            output = await self.work.pre({"tool_name": name, "tool_input": {"file_path": path}}, uid, None)
            return output["hookSpecificOutput"]["permissionDecision"]

        self.assertEqual(await decision(str(self.source)), "deny")
        self.work.turn_open = True
        self.assertEqual(await decision(str(self.other)), "deny")
        self.assertEqual(await decision(str(self.workspace / ".." / self.other.name)), "deny")
        self.assertEqual(await decision(str(self.source), None), "deny")
        self.assertEqual(await decision(str(self.source), name="Bash"), "deny")
        self.assertEqual(await decision(str(self.source), name="Edit"), "allow")
        self.assertFalse(self.work.quiet)
        await self.work.post({}, "id", None)
        self.assertTrue(self.work.quiet)

    async def test_check_fixed_and_bounded(self):
        """Execute real fixed argv without credential inheritance and cap retained output."""
        self.assertIn("error", await self.work.check({}))
        self.work.turn_open = True
        self.assertIn("error", await self.work.check({"argv": ["ignored"]}))
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "fake", "LIGHTHOUSE_RUNTIME_SESSION": "fake"}):
            result = await self.work.check({})
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["output"].splitlines()[0], "0")
        self.assertLessEqual(len(result["output"].encode()), 8192)
        self.assertTrue(self.work.quiet)

    async def test_check_timeout_reaps_direct_child(self):
        """Report the bounded check as incomplete without leaving a live direct child."""
        self.work.config = workspace_check.WorkConfiguration(
            (sys.executable, "-B", "-c", "import time; time.sleep(10)"), 0.1
        )
        self.work.turn_open = True
        result = await self.work.check(None)
        self.assertIn("timed out", result["error"])
        self.assertTrue(self.work.quiet)

    def test_config_rejects_unsafe_or_in_workspace_input(self):
        """Require a separately held config with fixed absolute executable and finite timeout."""
        path = self.root / "work.json"
        payload = {"check_argv": list(self.fixed), "check_timeout_seconds": 5}
        path.write_text(json.dumps(payload), encoding="utf-8")
        self.assertEqual(workspace_check.read_work_configuration(path, self.workspace).argv, self.fixed)
        for updates in ({"check_timeout_seconds": False}, {"check_timeout_seconds": float("inf")},
                        {"check_argv": ["python"]}, {"check_argv": []}, {"env": {}}):
            with self.subTest(updates=updates):
                path.write_text(json.dumps(payload | updates), encoding="utf-8")
                with self.assertRaises(ValueError):
                    workspace_check.read_work_configuration(path, self.workspace)
        inside = self.workspace / path.name
        inside.write_text(json.dumps(payload), encoding="utf-8")
        with self.assertRaises(ValueError):
            workspace_check.read_work_configuration(inside, self.workspace)

    def test_work_options_keep_separate_servers_and_fail_closed_hook(self):
        """Keep the six Node tools unchanged and enable only the proved host catalog."""
        config = SimpleNamespace(workspace=self.workspace, session_uid=None, model="test",
                                 home=self.root / "profile", max_budget_usd=1, max_turns=8)
        sdk = SimpleNamespace(ClaudeAgentOptions=dict, HookMatcher=dict)
        baseline = claude_runtime._options(sdk, config, "fixture-key", "node-server")
        options = claude_runtime._options(sdk, config, "fixture-key", "node-server", self.work)
        self.assertEqual(options["tools"], ["Read", "Edit"])
        self.assertEqual(options["allowed_tools"], baseline["allowed_tools"] + ["Read", "Edit", "mcp__work__check"])
        self.assertEqual(options["mcp_servers"]["lighthouse"], baseline["mcp_servers"]["lighthouse"])
        self.assertEqual(set(options["mcp_servers"]), {"lighthouse", "work"})
        self.assertEqual(options["permission_mode"], "dontAsk")
        self.assertEqual(options["setting_sources"], [])
        self.assertTrue(options["strict_mcp_config"])
        self.assertEqual(options["hooks"]["PreToolUse"][0]["on_failure"], "block")
