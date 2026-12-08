"""Prove exact host evidence and official SDK tool shape without invoking Codex."""

import json
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
import unittest
from unittest.mock import AsyncMock, Mock, patch
from lighthouse.common.v1 import communication_pb2 as wire

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import sys

import grpc
from lighthouse.node.messaging.v1 import messaging_pb2 as messages

from src.backend.domain.errors.messaging import AppServerUnavailable
from src.backend.infrastructure.adapters import codex_runtime
from src.backend.infrastructure.adapters.codex_app_server import AppServer
from src.backend.infrastructure.adapters.codex_runtime import Configuration, _configuration, _deliver, _history, _text
from src.backend.infrastructure.adapters.runtime_node_client import HOST_TOKEN_ENV, RuntimeNodeClient
from tests.test_registry_enrollment_pg import _certificate


class HostEvidenceTests(unittest.TestCase):
    """Separate user-input evidence from invented acknowledgement or replies."""

    def test_config_preapproves_only_current_lighthouse_tools(self):
        path = Path("unused")
        argv = _configuration(Configuration(path, path, path, path, path, "127.0.0.1:1", "fixture", None))
        settings = {name: json.loads(value) for name, value in (arg.split("=", 1) for arg in argv[1::2])}
        expected = {
            "lighthouse_project_context", "lighthouse_prepare_message", "lighthouse_submit_message",
            "lighthouse_acknowledge_read", "lighthouse_sent_status", "lighthouse_conversation",
        }
        self.assertEqual(
            {name: value for name, value in settings.items() if "approval_mode" in name or "default_tools" in name},
            {f"mcp_servers.lighthouse.tools.{tool}.approval_mode": "approve" for tool in expected},
        )
        self.assertEqual(settings["approval_policy"], "never")
        self.assertEqual(settings["sandbox_mode"], "read-only")
        self.assertEqual(settings["shell_environment_policy.inherit"], "none")
        self.assertEqual(settings["shell_environment_policy.exclude"], [HOST_TOKEN_ENV])
        self.assertEqual(settings["mcp_servers.lighthouse.env_vars"], [HOST_TOKEN_ENV])
        self.assertNotIn("mcp_servers.lighthouse.env", settings)

    def test_same_uid_with_changed_input_is_uncertain(self):
        uid = "00000000-0000-4000-8000-000000000123"
        original = 'LIGHTHOUSE_INPUT {"message":{"uid":"'+uid+'","content":"original"}}'
        altered = original.replace("original", "changed")
        item = {"type": "userMessage", "content": [{"type": "text", "text": original, "text_elements": []}]}
        thread = {"turns": [{"items": [item]}]}
        self.assertTrue(_history(thread, uid, original))
        self.assertFalse(AppServer.matches({**item, "type": "agentMessage"}, original))
        with self.assertRaises(AppServerUnavailable):
            _history(thread, uid, altered)
        with self.assertRaises(AppServerUnavailable):
            _history({}, uid, original)

    def test_partial_empty_turn_history_is_uncertain(self):
        """A summarized or unloaded list cannot establish absence before submission."""
        uid = "00000000-0000-4000-8000-000000000123"
        for view in ("summary", "notLoaded"):
            with self.subTest(view=view), self.assertRaises(AppServerUnavailable):
                _history({"turns": [{"itemsView": view, "items": []}]}, uid, "expected")
        self.assertFalse(_history({"turns": [{"itemsView": "full", "items": []}]}, uid, "expected"))


class RetriedHostEvidenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_interrupted_same_context_reuses_exact_input_without_second_turn(self):
        """A retained exact input after interruption cannot start a duplicate turn."""
        uid = "00000000-0000-4000-8000-000000000123"
        first = wire.DeliveryOffer(message=wire.Message(uid=uid, content="fixture"),
                                   correlation_uid="same-correlation", offer_count=1)
        retry = wire.DeliveryOffer()
        retry.CopyFrom(first)
        retry.offer_count = 2
        self.assertEqual(_text(first), _text(retry))
        self.assertNotIn("offer_count", _text(retry))
        item = {"type": "userMessage", "content": [{"type": "text", "text": _text(first)}]}
        app = Mock()
        app.call = AsyncMock(return_value={"thread": {"id": "same-thread", "turns": [{"items": [item]}]}})
        self.assertTrue(await _deliver(app, "same-thread", Path("unused"), retry, fresh=False))
        app.call.assert_awaited_once_with("thread/read", {"threadId": "same-thread", "includeTurns": True})
        app.watch_input.assert_not_called()

    async def test_rejected_confirmation_does_not_restart_input_beyond_backoff(self):
        """The real loop handles denial, a reoffer without positive history, then later work."""
        project, role = str(uuid4()), str(uuid4())

        def make_offer():
            message = wire.Message(
                uid=str(uuid4()), project_uid=project, content="fixture",
                sender=wire.Participant(owner=wire.Owner()),
                recipient=wire.Participant(project_role_uid=role),
            )
            message.created_datetime.FromJsonString("2026-12-08T00:00:00Z")
            return wire.DeliveryOffer(message=message, correlation_uid=str(uuid4()), offer_count=1)

        initial, later = make_offer(), make_offer()
        reoffer = wire.DeliveryOffer(message=initial.message, correlation_uid=initial.correlation_uid, offer_count=2)
        submissions = []
        app = Mock()
        app.input_accepted.is_set.return_value = True
        app.input_accepted.wait = AsyncMock()
        thread = {"id": "same-thread", "status": {"type": "idle"}, "turns": [{"itemsView": "full", "items": []}]}

        async def host_call(method, args):
            if method == "turn/start":
                submissions.append(args["clientUserMessageId"])
                return {}
            return {"thread": thread}

        app.call = AsyncMock(side_effect=host_call)

        @asynccontextmanager
        async def host(*args):
            yield app

        denied = grpc.aio.AioRpcError(grpc.StatusCode.PERMISSION_DENIED, (), ())
        channel = Mock()
        client = RuntimeNodeClient(channel)
        client.take_next = AsyncMock(side_effect=[initial, reoffer, later, StopAsyncIteration()])
        client.report_observation = AsyncMock()
        reports = []

        async def rpc(method, request, token):
            if method == "ReportOutcome":
                reports.append(request)
                return messages.ReportOutcomeResponse()
            self.assertEqual(method, "ConfirmDelivery")
            if request.message_uid == initial.message.uid:
                raise denied
            return messages.ConfirmDeliveryResponse(envelope=wire.Envelope(
                message=later.message, status=wire.MESSAGE_STATUS_DELIVERED,
            ))

        client.call = AsyncMock(side_effect=rpc)
        path = Path("unused")
        config = Configuration(path, path, path, path, path, "127.0.0.1:1", "fixture", None)
        with patch.object(codex_runtime, "app_server", host), patch("builtins.print"), self.assertRaises(StopAsyncIteration):
            await codex_runtime._serve(client, "synthetic", config)
        self.assertEqual(submissions, [initial.message.uid, later.message.uid])
        self.assertEqual([(item.message_uid, item.correlation_uid, item.offer_count, item.outcome) for item in reports],
                         [(initial.message.uid, initial.correlation_uid, 2, wire.HANDOFF_OUTCOME_UNCERTAIN)])



class StdioCatalogTests(unittest.IsolatedAsyncioTestCase):
    """Discover the actual official SDK 2.3 child catalog without data or model I/O."""

    async def test_bridge_discovery_uses_only_the_six_bound_tools(self):
        with TemporaryDirectory(prefix="lighthouse-mcp-catalog-") as directory:
            certificate, _ = _certificate()
            ca = Path(directory) / "ca.pem"
            ca.write_bytes(certificate)
            parameters = StdioServerParameters(
                command=sys.executable,
                args=["-m", "src.backend.infrastructure.adapters.codex_stdio_bridge",
                      "--target", "127.0.0.1:1", "--ca-file", str(ca)],
                env={HOST_TOKEN_ENV: "synthetic-test-bearer-never-transmitted"},
            )
            async with stdio_client(parameters) as (reader, writer):
                async with ClientSession(reader, writer) as session:
                    await session.initialize()
                    tools = (await session.list_tools()).tools
        self.assertEqual({tool.name for tool in tools}, {
            "lighthouse_project_context", "lighthouse_prepare_message", "lighthouse_submit_message",
            "lighthouse_acknowledge_read", "lighthouse_sent_status", "lighthouse_conversation",
        })

class CodexObservedStateTests(unittest.TestCase):
    """Map only supported host status facts, rather than inferring work from Session."""

    def test_thread_state_and_waiting_on_user_input(self):
        from src.backend.domain.runtime_observation import OperationalState
        from src.backend.infrastructure.adapters.codex_runtime import observed_host_state

        for status, expected in (
            ({"type": "idle"}, OperationalState.IDLE),
            ({"type": "active", "activeFlags": []}, OperationalState.BUSY),
            ({"type": "active", "activeFlags": ["waitingOnUserInput"]}, OperationalState.AWAITING_INPUT),
            (
                {"type": "active", "activeFlags": ["waitingOnApproval"]},
                OperationalState.AWAITING_INPUT,
            ),
            ({"type": "notLoaded"}, OperationalState.UNKNOWN),
            (None, OperationalState.UNKNOWN),
        ):
            with self.subTest(status=status):
                self.assertIs(observed_host_state({"status": status}), expected)
