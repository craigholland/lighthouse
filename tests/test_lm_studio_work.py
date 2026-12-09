"""Exercise the model-local work route, including a real edit during a controlled cut."""

import asyncio
from dataclasses import replace
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from lighthouse.common.v1 import communication_pb2 as wire

from src.backend.domain.errors import messages
from src.backend.infrastructure.adapters import lm_studio_runtime as lm, lm_studio_work as work
from src.backend.infrastructure.adapters.workspace_check import WorkConfiguration


class WorkTests(unittest.IsolatedAsyncioTestCase):
    """Keep local actions separate from Node and verify checkpoint order."""

    async def asyncSetUp(self):
        """Use only owned source and a fixed local check in an isolated workspace."""
        scope = TemporaryDirectory()
        self.addCleanup(scope.cleanup)
        self.root = Path(scope.name).resolve()
        self.workspace = self.root / "work"
        self.workspace.mkdir()
        self.source = self.workspace / "branch.py"
        self.source.write_bytes(b"old\n")
        self.outside = self.root / "outside.py"
        self.outside.write_bytes(b"protected fixture\n")
        self.work = work.LMWork(self.workspace, WorkConfiguration(
            (sys.executable, "-B", "-c", "from pathlib import Path; assert Path('branch.py').read_text()=='new\\n'"), 5))
        self.config = lm.Configuration(str(uuid4()), "localhost:1", self.outside, self.outside,
                                       lm.local_endpoint("http://127.0.0.1:1234"), "test-model",
                                       self.root / "context.json", False, self.work)

    async def tool(self, name, **data):
        """Call the production local dispatcher and decode its bounded result."""
        return json.loads(await self.work.execute(name, data))

    async def test_file_scope_and_exact_edit(self):
        """Reject outside, traversal, wrong args, ambiguous and repeat edits."""
        for raw in (str(self.outside), "../outside.py", "missing", "."):
            self.assertIn("error", await self.tool("work_read", path=raw))
        self.assertIn("error", await self.tool("work_check", argv=["no"]))
        self.assertEqual(await self.tool("work_read", path="branch.py"), {"content": "old\n"})
        self.source.write_bytes(b"aaaa")
        self.assertIn("error", await self.tool("work_edit", path="branch.py", old_text="aaa", new_text="new"))
        self.assertEqual(self.source.read_bytes(), b"aaaa")
        self.source.write_bytes(b"old\n")
        self.assertEqual(await self.tool("work_edit", path="branch.py", old_text="old\n", new_text="new\n"),
                         {"changed": True})
        self.assertIn("error", await self.tool("work_edit", path="branch.py", old_text="old\n", new_text="new\n"))
        self.assertEqual((await self.tool("work_check"))["exit_code"], 0)
        self.assertEqual(self.outside.read_bytes(), b"protected fixture\n")

    async def test_work_functions_use_matching_results_and_never_call_node_tools(self):
        """Send real Read/Edit/Check results through the production continuation loop."""
        work_tools = work.functions()
        mcp = SimpleNamespace(call_tool=AsyncMock())
        calls = [("work_read", {"path": "branch.py"}),
                 ("work_edit", {"path": "branch.py", "old_text": "old\n", "new_text": "new\n"}),
                 ("work_check", {})]
        snapshots = []
        async def post(_http, _endpoint, body):
            snapshots.append((body.get("previous_response_id"), body["input"]))
            if len(snapshots) <= len(calls):
                name, params = calls[len(snapshots) - 1]
                return {"id": "resp_r"+str(len(snapshots)), "output": [
                    {"type": "function_call", "name": name, "call_id": "c"+str(len(snapshots)),
                     "arguments": json.dumps(params)}]}
            return {"id": "resp_r4", "output": [{"type": "message", "content": [
                {"type": "output_text", "text": "Done"}]}]}

        with patch.object(lm, "post", side_effect=post):
            result = await lm.turn(None, mcp, self.config, lm.InFlight("bootstrap"), "test", None, work_tools)
        self.assertEqual(result, "resp_r4")
        self.assertEqual([row[0] for row in snapshots], [None, "resp_r1", "resp_r2", "resp_r3"])
        self.assertEqual([row[1][0]["call_id"] for row in snapshots[1:]], ["c1", "c2", "c3"])
        self.assertEqual([json.loads(row[1][0]["output"]) for row in snapshots[1:]],
                         [{"content": "old\n"}, {"changed": True}, {"exit_code": 0, "output": ""}])
        mcp.call_tool.assert_not_awaited()

    async def test_unsettled_check_keeps_offer_dirty_without_delivery_confirmation(self):
        """Stop on unsettled Check without continuing LM or confirming the offer."""
        offer = wire.DeliveryOffer(
            message=wire.Message(uid=str(uuid4())),
            correlation_uid=str(uuid4()),
            disposition=wire.DELIVERY_DISPOSITION_NEW_INPUT,
        )
        reply = {"id": "resp_check", "output": [
            {"type": "function_call", "name": "work_check", "call_id": "check", "arguments": "{}"}
        ]}
        client = SimpleNamespace(confirm_delivery=AsyncMock())
        with lm.checkpoint_writer(self.config.checkpoint) as checkpoint:
            initial = checkpoint.open(self.config.runtime_uid, self.config.model, self.config.endpoint, initialize=True)
            with (patch.object(lm, "post", AsyncMock(return_value=reply)) as post,
                  patch.object(work, "run_workspace_check", AsyncMock(
                      side_effect=RuntimeError(messages.WORK_CHECK_UNSETTLED)))):
                with self.assertRaisesRegex(lm.ContextUnavailable, messages.WORK_CHECK_UNSETTLED):
                    await lm.accept_offer(checkpoint, initial, offer, None, None, self.config, work.functions(),
                                          client, "fixture-session")
            post.assert_awaited_once()
            client.confirm_delivery.assert_not_awaited()
            pending = json.loads(self.config.checkpoint.read_bytes())
            self.assertEqual(pending["in_flight"], {
                "kind": "message", "message_uid": offer.message.uid, "correlation_uid": offer.correlation_uid,
            })
            self.assertEqual(pending["previous_response_id"], initial.previous_response_id)

    async def test_actual_edit_survives_cancellation_and_dirty_restart_refuses_before_auth(self):
        """Exercise an edit, then prove unchanged dirty checkpoint blocks all re-entry work."""
        with lm.checkpoint_writer(self.config.checkpoint) as checkpoint:
            initial = checkpoint.open(self.config.runtime_uid, self.config.model, self.config.endpoint, initialize=True)
            marker = lm.InFlight("bootstrap")
            dirty = checkpoint.begin(initial, marker)
            async def cut_after_receiving_result(_http, _endpoint, body):
                if "previous_response_id" not in body:
                    return {"id": "resp_edit", "output": [{"type": "function_call", "name": "work_edit", "call_id": "c",
                        "arguments": json.dumps({"path": "branch.py", "old_text": "old", "new_text": "new"})}]}
                self.assertEqual(body["input"][0]["call_id"], "c")
                self.assertEqual(json.loads(body["input"][0]["output"]), {"changed": True})
                self.assertEqual(self.source.read_bytes(), b"new\n")
                self.assertEqual(json.loads(self.config.checkpoint.read_text())["in_flight"]["kind"], dirty.in_flight.kind)
                raise asyncio.CancelledError

            with patch.object(lm, "post", side_effect=cut_after_receiving_result):
                with self.assertRaises(asyncio.CancelledError):
                    await lm.turn(None, None, self.config, marker, "test", None, work.functions())
            before = self.config.checkpoint.read_bytes()
        with (patch.object(lm, "node_channel") as channel, patch.object(lm, "post", AsyncMock()) as post,
              patch.object(work.LMWork, "execute", AsyncMock()) as dispatch):
            with self.assertRaises(lm.ContextUnavailable):
                await lm.run(replace(self.config, initialize=False))
        channel.assert_not_called()
        post.assert_not_awaited()
        dispatch.assert_not_awaited()
        self.assertEqual(self.config.checkpoint.read_bytes(), before)
        self.assertEqual(self.source.read_bytes(), b"new\n")
