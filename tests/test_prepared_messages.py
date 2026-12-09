"""Exercise prepared references with the installed adapter tool consumers."""

import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

import grpc
import httpx2
from lighthouse.common.v1 import communication_pb2 as common
from lighthouse.node.messaging.v1 import messaging_pb2 as wire
from lighthouse.node.messaging.v1.messaging_pb2_grpc import (
    RuntimeMessagingServiceServicer, add_RuntimeMessagingServiceServicer_to_server,
)
from mcp import ClientSession
from mcp.client import Client
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.client.streamable_http import streamable_http_client

from src.backend.domain.communication import HostReceipt, ReceiptMilestone
from src.backend.infrastructure.adapters import claude_runtime as claude, dot_runtime as dot
from src.backend.infrastructure.adapters.prepared_messages import PreparedMessages
from src.backend.infrastructure.adapters.runtime_node_client import HOST_TOKEN_ENV
from src.backend.services.api.communication_wire import read_offer
from tests.test_registry_enrollment_pg import _certificate


def candidate():
    """Build one complete synthetic candidate with optional reply attribution."""
    message = common.Message(uid=str(uuid4()), project_uid=str(uuid4()), reply_to_uid=str(uuid4()),
        sender=common.Participant(project_role_uid=str(uuid4())), recipient=common.Participant(owner=common.Owner()),
        content="Prepared reference fixture",
    )
    message.created_datetime.FromJsonString("2026-12-09T00:00:00Z")
    return message


def accepted(message):
    """Return the same authoritative native response the Runtime client expects."""
    envelope = common.Envelope(message=message, status=common.MESSAGE_STATUS_PENDING)
    envelope.accepted_datetime.FromJsonString("2026-12-09T00:00:01Z")
    return wire.SubmitMessageResponse(envelope=envelope)


@asynccontextmanager
async def connect(app, bearer=None):
    """Use the installed official SDK against the actual ASGI handler."""
    target = app.app if bearer else app
    headers = {"Authorization": "Bearer " + bearer} if bearer else {}
    async with target.router.lifespan_context(target), httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=app), headers=headers,
    ) as http:
        connection = streamable_http_client("http://127.0.0.1:18743/mcp", http_client=http)
        async with Client(connection, mode="auto") as client:
            yield client


def draft(message):
    """Return the existing Prepare request shape without preparing in the harness."""
    return {"draft": {"project_uid": message.project_uid, "recipient": {"owner": {}}, "content": message.content,
                      "reply_to_uid": message.reply_to_uid}}


class PreparedMessageTests(unittest.IsolatedAsyncioTestCase):
    async def test_bounds_immutable_bytes_and_age(self):
        now = 0
        scope = PreparedMessages(clock=lambda: now)
        first = str(uuid4())
        source = bytearray(b"whole")
        scope.remember(first, source)
        source[:] = b"other"
        self.assertEqual(scope.lookup(first), b"whole")
        for _ in range(15):
            scope.remember(str(uuid4()), b"data")
        excess = str(uuid4())
        scope.remember(excess, b"overflow")
        self.assertIsNone(scope.lookup(excess))
        now = 300
        self.assertIsNone(scope.lookup(first))
        scope.remember(first, b"x" * (256 * 1024))
        scope.remember(excess, b"y")
        self.assertIsNone(scope.lookup(excess))
        scope.close()
        self.assertIsNone(scope.lookup(first))

    async def test_late_unknown_is_not_erased_and_waiter_never_dispatches_after_close(self):
        first, replacement = PreparedMessages(), PreparedMessages()
        current = first
        uid = str(uuid4())
        first.remember(uid, b"old")
        replacement.remember(uid, b"new")
        entered, finish = asyncio.Event(), asyncio.Event()

        async def send(payload):
            self.assertEqual(payload, b"old")
            entered.set()
            await finish.wait()
            return {"error": "unconfirmed", "outcome_unknown": True}

        send = AsyncMock(side_effect=send)
        running = asyncio.create_task(first.submit(uid, send, current=lambda: current))
        await entered.wait()
        queued = asyncio.create_task(first.submit(uid, send, current=lambda: current))
        first.close()
        current = replacement
        finish.set()
        self.assertTrue((await running)["outcome_unknown"])
        self.assertNotIn("outcome_unknown", await queued)
        send.assert_awaited_once()
        self.assertEqual(replacement.lookup(uid), b"new")

    async def test_dot_live_subscription_accepts_uid_and_invalidates_late_prepare(self):
        expected = candidate()
        state = dot.DotEvents(uuid4())
        subscription = dot._Subscription("verified", "https://fixture.example/mcp", "fixture",
                                         datetime.now(UTC) + timedelta(minutes=5))
        state._select(subscription)
        rpc = AsyncMock()
        node = SimpleNamespace(call=rpc)
        signals = None
        submissions = 0

        async def execute(method, request, _token):
            nonlocal submissions
            if method == "PrepareMessage":
                if signals:
                    signals[0].set()
                    await signals[1].wait()
                return wire.PrepareMessageResponse(message=expected)
            self.assertEqual((method, request.message), ("SubmitMessage", expected))
            submissions += 1
            statuses = (grpc.StatusCode.CANCELLED, grpc.StatusCode.PERMISSION_DENIED)
            if submissions <= len(statuses):
                raise grpc.aio.AioRpcError(statuses[submissions - 1], (), ())
            return accepted(expected)

        rpc.side_effect = execute
        async with connect(dot._app(state, node, "fixture-session", b"fixture"), "fixture") as client:
            tools = (await client.list_tools()).tools
            submit = next(tool for tool in tools if tool.name == "lighthouse_submit_message")
            self.assertEqual(set(submit.input_schema["properties"]), {"message", "message_uid"})
            self.assertEqual(len(tools), 6)
            ref = {"message_uid": expected.uid}
            for args in (ref, {}, ref | {"message": {}}, ref | {"unknown": 1}):
                self.assertTrue((await client.call_tool(submit.name, args)).is_error)
            rpc.assert_not_awaited()
            preparation = await client.call_tool("lighthouse_prepare_message", draft(expected))
            self.assertFalse(preparation.is_error)
            self.assertEqual([item.args[0] for item in rpc.await_args_list], ["PrepareMessage"])
            for _ in range(2):
                result = await client.call_tool(submit.name, ref)
                self.assertTrue(json.loads(result.content[0].text)["outcome_unknown"])
            self.assertFalse((await client.call_tool(submit.name, ref)).is_error)
            full = json.loads(preparation.content[0].text)["message"]
            self.assertFalse((await client.call_tool(submit.name, {"message": full})).is_error)
            self.assertEqual(submissions, 4)

            signals = (asyncio.Event(), asyncio.Event())
            waiting = asyncio.create_task(client.call_tool("lighthouse_prepare_message", draft(expected)))
            await asyncio.wait_for(signals[0].wait(), 2)
            state._select(dot._Subscription("replacement", subscription.url, subscription.secret, subscription.expires))
            signals[1].set()
            self.assertFalse((await waiting).is_error)
            self.assertTrue((await client.call_tool(submit.name, ref)).is_error)
            self.assertEqual(submissions, 4)

    async def test_claude_references_remain_open_past_early_receipt_only(self):
        expected = candidate()
        offer = read_offer(common.DeliveryOffer(message=expected, correlation_uid=str(uuid4()), offer_count=1,
            disposition=common.DELIVERY_DISPOSITION_NEW_INPUT,
        ))
        config = SimpleNamespace(task_timeout_seconds=3)
        gateway = claude.ClaudeGateway(Mock(), Mock(), config, "fixture", asyncio.get_running_loop())
        node = SimpleNamespace(call=AsyncMock(side_effect=[wire.PrepareMessageResponse(message=expected), accepted(expected)]))
        ready, finish = asyncio.Event(), asyncio.Event()
        ready.set()
        server = claude._tool_server(node, "synthetic", ready, prepared_scope=lambda: gateway.prepared)

        async def turn(*_args, **_kwargs):
            await finish.wait()
            return SimpleNamespace(session_id=gateway.session_uid, is_error=False)

        receipt = HostReceipt(offer.message.uid, offer.correlation_uid, ReceiptMilestone.DELIVERED)
        with (patch.object(claude, "_turn", side_effect=turn),
              patch.object(claude, "_HISTORY_INTERVAL", 0.01),
              patch.object(claude.ClaudeGateway, "_retained", AsyncMock(return_value=receipt))):
            async with connect(server.streamable_http_app(host="127.0.0.1", stateless_http=True, json_response=True)) as client:
                self.assertEqual(await gateway._accept(offer), receipt)
                self.assertIsNotNone(gateway.prepared)
                try:
                    self.assertFalse((await client.call_tool("lighthouse_prepare_message", draft(expected))).is_error)
                    ref = {"message_uid": expected.uid}
                    self.assertFalse((await client.call_tool("lighthouse_submit_message", ref)).is_error)
                    self.assertEqual(node.call.await_args.args[1].message, expected)
                finally:
                    finish.set()
                    await gateway.settle()
                self.assertTrue((await client.call_tool("lighthouse_submit_message", ref)).is_error)
        self.assertEqual(node.call.await_count, 2)

    async def test_codex_opt_in_stdio_forwards_uid_and_default_stays_canonical(self):
        original = candidate()
        calls = []

        class FixtureNode(RuntimeMessagingServiceServicer):
            async def PrepareMessage(self, request, context):
                return wire.PrepareMessageResponse(message=original)

            async def SubmitMessage(self, request, context):
                calls.append(request.message.SerializeToString())
                return accepted(original)

        certificate, key = _certificate()
        node = grpc.aio.server()
        port = node.add_secure_port("127.0.0.1:0", grpc.ssl_server_credentials(((key, certificate),)))
        add_RuntimeMessagingServiceServicer_to_server(FixtureNode(), node)
        await node.start()
        try:
            with TemporaryDirectory(prefix="lighthouse-prepared-stdio-") as directory:
                ca = Path(directory) / "ca.pem"
                ca.write_bytes(certificate)
                for enabled in (False, True):
                    flags = ["--prepared-message-references"] if enabled else []
                    params = StdioServerParameters(command=sys.executable, args=[
                        "-m", "src.backend.infrastructure.adapters.codex_stdio_bridge",
                        "--target", f"localhost:{port}", "--ca-file", str(ca), *flags,
                    ], env={HOST_TOKEN_ENV: "synthetic"})
                    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as session:
                        await session.initialize()
                        tools = (await session.list_tools()).tools
                        submit = next(tool for tool in tools if tool.name == "lighthouse_submit_message")
                        self.assertEqual("message_uid" in submit.input_schema["properties"], enabled)
                        self.assertEqual(len(tools), 6)
                        prep = await session.call_tool("lighthouse_prepare_message", draft(original))
                        self.assertFalse(prep.is_error)
                        self.assertEqual(calls, [])
                        result = await session.call_tool(submit.name, {"message_uid": original.uid})
                        self.assertEqual(result.is_error, not enabled)
            self.assertEqual(calls, [original.SerializeToString()])
        finally:
            await node.stop(0)
