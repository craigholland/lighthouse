"""Exercise Dot event, callback and polling boundaries with only synthetic I/O."""

import asyncio
import json
import base64
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from importlib.util import find_spec
import socket
import unittest
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

import grpc
import httpx2
from lighthouse.node.messaging.v1 import messaging_pb2 as messages
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError
from mcp.types import Request, Result

from src.backend.domain.communication import DeliveryDisposition, DeliveryOffer
from src.backend.domain.message import Message, Participant, ParticipantKind
from src.backend.infrastructure.adapters import dot_runtime as dot, dot_webhook as webhook
from src.backend.infrastructure.adapters.runtime_node_client import RuntimeNodeClient
from src.backend.services.api.communication_wire import read_message


class DotRuntimeTests(unittest.IsolatedAsyncioTestCase):
    """Prove only an exact, verified and unexpired subscription receives a first offer."""

    def setUp(self):
        super().setUp()
        self.state = dot.DotEvents(uuid4())
        self.params = {"name": dot.EVENT_NAME, "arguments": {"context_uid": str(self.state.context_uid)},
            "delivery": {"mode": "webhook", "url": "https://callbacks.example.com/mcp",
                         "secret": "whsec_" + base64.b64encode(bytes(32)).decode()}, "ttlMs": 15000}
        self.input = DeliveryOffer(Message(uuid4(), uuid4(), Participant(ParticipantKind.OWNER),
            Participant(ParticipantKind.PROJECT_ROLE, uuid4()), "Synthetic input", datetime.now(UTC)), uuid4(),
            disposition=DeliveryDisposition.NEW_INPUT)

    async def test_verified_subscribe_expiry_and_exact_unsubscribe(self):
        async def echo(_url, _secret, _sub, _id, payload, **_options):
            return {"challenge": payload["challenge"]}

        params = dot._EventParams.model_validate(self.params)
        with patch.object(dot, "post_signed", new_callable=AsyncMock) as post:
            post.return_value = {"challenge": "not-original"}
            with self.assertRaises(MCPError):
                await self.state.subscribe(None, params)
            self.assertIsNone(self.state.current())
            post.side_effect = echo
            result = await self.state.subscribe(None, params)
            active = self.state.current()
            self.assertEqual(active.uid, result["id"])
            self.assertLessEqual(active.expires, datetime.now(UTC) + timedelta(seconds=15))
            other = dot._EventParams.model_validate(self.params | {"delivery": self.params["delivery"] | {
                "url": "https://other.example.com/mcp"}})
            with self.assertRaises(MCPError):
                await self.state.subscribe(None, other)
            self.assertIs(self.state.current(), active)
            await self.state.unsubscribe(None, other)
            self.assertIs(self.state.current(), active)
            await self.state.unsubscribe(None, params)
            self.assertIsNone(self.state.current())

    async def test_no_reoffer_or_destination_switch_and_no_transport_receipt(self):
        params = dot._EventParams.model_validate(self.params)
        active = dot._Subscription("first", self.params["delivery"]["url"], self.params["delivery"]["secret"],
                                   datetime.now(UTC) + timedelta(seconds=60))
        self.state._selected = active
        client = RuntimeNodeClient(Mock())
        claim_attempts = []

        async def claim(request, **kwargs):
            claim_attempts.append((request.SerializeToString(), kwargs["metadata"]))
            self.assertFalse(request.idempotent_acceptance)
            self.assertEqual(request.host_context_ref, dot.context_reference(self.state.context_uid))
            if len(claim_attempts) == 1:
                raise grpc.aio.AioRpcError(grpc.StatusCode.UNAVAILABLE, (), (("lighthouse-claim-rolled-back", "true"),))
            await self.state.unsubscribe(None, params)
            self.state._selected = replace(active, uid="replacement")
            return messages.TakeNextResponse(offer=dot_offer)

        async def sleep(seconds):
            if seconds == 1:
                raise asyncio.CancelledError

        from src.backend.services.api.communication_wire import write_offer
        dot_offer = write_offer(self.input)
        client._messages.TakeNext = AsyncMock(side_effect=claim)
        with patch.object(dot, "post_signed", new_callable=AsyncMock) as post, patch.object(
            dot.asyncio, "sleep", side_effect=sleep,
        ):
            with self.assertRaises(asyncio.CancelledError):
                await dot._poll(client, "synthetic", self.state)
            self.assertEqual(claim_attempts, [claim_attempts[0]] * 2)
            post.assert_not_awaited()
            current = self.state.current()
            await self.state.send_first(current, replace(self.input, offer_count=2, disposition=DeliveryDisposition.EVIDENCE_ONLY))
            post.assert_not_awaited()
            retry = replace(self.input, offer_count=2, correlation_uid=uuid4())
            self.assertIsNone(await self.state.send_first(current, retry))
            post.assert_awaited_once()
            self.assertEqual(post.await_args.args[3], str(retry.correlation_uid))
            self.state._selected = replace(current, expires=datetime.now(UTC))
            await self.state.send_first(current, self.input)
            post.assert_awaited_once()

    async def test_no_subscription_means_no_claim(self):
        client = AsyncMock()
        with patch.object(dot.asyncio, "sleep", side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):
                await dot._poll(client, "synthetic", self.state)
        client.take_next.assert_not_awaited()

    async def test_dot_mcp_app_requires_one_transport_bearer(self):
        class ASGI:
            async def __call__(self, _scope, _receive, send):
                await send({"type": "http.response.start", "status": 204, "headers": []})
                await send({"type": "http.response.body", "body": b""})
        app = dot._PrivateAccess(ASGI(), b"synthetic")
        for values, expected in (([], 401), ([b"Bearer wrong"], 401),
                ([b"Bearer synthetic", b"Bearer synthetic"], 401), ([b"Bearer synthetic"], 204)):
            send = AsyncMock()
            await app({"type": "http", "headers": [(b"authorization", v) for v in values]}, AsyncMock(), send)
            self.assertEqual(send.await_args_list[0].args[0]["status"], expected)

    @unittest.skipUnless(find_spec('standardwebhooks'), 'optional Dot signer not installed')
    async def test_webhook_rejects_mixed_dns_and_signs_exact_body_to_pinned_address(self):
        url = self.params["delivery"]["url"]
        secret = self.params["delivery"]["secret"]
        event = {"eventId": "same", "data": {"content": "Synthetic"}}
        public = (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("93.184.216.34", 443))
        private = (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", 443))
        with patch.object(asyncio.get_running_loop(), "getaddrinfo", new_callable=AsyncMock) as dns, patch.object(
                webhook, "_post", return_value=None) as send:
            dns.return_value = [public, private]
            with self.assertRaises(ValueError):
                await webhook.post_signed(url, secret, "sub", "same", event)
            send.assert_not_called()
            dns.return_value = [public]
            await webhook.post_signed(url, secret, "sub", "same", event)
            host, path, family, address, _, body, headers, verification = send.call_args.args
            self.assertEqual((host, path, family, address), ("callbacks.example.com", "/mcp", socket.AF_INET, public[4]))
            self.assertEqual((headers["webhook-id"], headers["X-MCP-Subscription-Id"]), ("same", "sub"))
            self.assertIn("webhook-signature", headers)
            self.assertEqual(body, b'{"eventId":"same","data":{"content":"Synthetic"}}')
            self.assertFalse(verification)

    async def test_sdk_discovers_modern_events_and_six_tools_over_the_asgi_boundary(self):
        app = dot._app(self.state, AsyncMock(), "unused", b"synthetic")
        discovery = []

        async def observe(response):
            data = await response.aread()
            if b'"supportedVersions"' in data:
                discovery.append(response.json()["result"])

        class EventCatalog(Result):
            events: list[dict]

        async with app.app.router.lifespan_context(app.app):
            async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app),
                    headers={"Authorization": "Bearer synthetic"},
                    event_hooks={"response": [observe]}) as http:
                connection = streamable_http_client("http://127.0.0.1:18743/mcp", http_client=http)
                async with Client(connection, mode="auto") as client:
                    self.assertEqual(client.protocol_version, "2026-07-28")
                    self.assertEqual(len((await client.list_tools()).tools), 6)
                    catalog = await client.session.send_request(
                        Request(method="events/list", params=dot._EventParams()), EventCatalog,
                    )
                    self.assertEqual([e["name"] for e in catalog.events], [dot.EVENT_NAME])
        self.assertEqual(len(discovery), 1)
        self.assertIn("events", discovery[0]["capabilities"])

    async def test_installed_submit_tool_distinguishes_uncertainty_from_conflict(self):
        class NodeFailure(grpc.RpcError):
            def __init__(self, status):
                super().__init__("Private Node details must not be returned")
                self.status = status

            def code(self):
                return self.status

        self.state._selected = dot._Subscription("sub", self.params["delivery"]["url"],
            self.params["delivery"]["secret"], datetime.now(UTC) + timedelta(seconds=60))
        node = AsyncMock()
        app = dot._app(self.state, node, "synthetic-session", b"synthetic")
        prepared = dot.delivery_event(self.input, self.state.context_uid)["data"]["message"]
        async with app.app.router.lifespan_context(app.app):
            async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app),
                    headers={"Authorization": "Bearer synthetic"}) as http:
                connection = streamable_http_client("http://127.0.0.1:18743/mcp", http_client=http)
                async with Client(connection, mode="auto") as client:
                    for code in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED,
                                 grpc.StatusCode.CANCELLED, grpc.StatusCode.UNKNOWN,
                                 grpc.StatusCode.ALREADY_EXISTS, grpc.StatusCode.PERMISSION_DENIED):
                        with self.subTest(code=code):
                            node.call.side_effect = NodeFailure(code)
                            result = await client.call_tool("lighthouse_submit_message", {"message": prepared})
                            self.assertTrue(result.is_error)
                            error = json.loads(result.content[0].text)
                            if code == grpc.StatusCode.ALREADY_EXISTS:
                                self.assertEqual(error, {"error": "Message UID identifies a different Message"})
                            else:
                                self.assertEqual(error, {"error": "Communication could not be confirmed",
                                    "outcome_unknown": code != grpc.StatusCode.PERMISSION_DENIED})
                            method, sent, token = node.call.await_args.args
                            self.assertEqual((method, sent.message.uid, token),
                                             ("SubmitMessage", prepared["uid"], "synthetic-session"))


    async def test_installed_submit_keeps_every_field_and_unknown_through_real_client_retry(self):
        """Use the installed tool and real native client with only transport faults faked."""
        self.state._selected = dot._Subscription("sub", self.params["delivery"]["url"],
            self.params["delivery"]["secret"], datetime.now(UTC) + timedelta(seconds=60))
        node = RuntimeNodeClient(Mock())
        reply_uid = uuid4()
        offer = replace(self.input, message=replace(self.input.message, reply_to_uid=reply_uid))
        payload = dot.delivery_event(offer, self.state.context_uid)["data"]["message"]
        send = node._messages.SubmitMessage = AsyncMock(side_effect=[
            grpc.aio.AioRpcError(grpc.StatusCode.UNAVAILABLE, (), ()),
            grpc.aio.AioRpcError(grpc.StatusCode.PERMISSION_DENIED, (), ()),
        ])
        prepare = node._messages.PrepareMessage = AsyncMock()
        app = dot._app(self.state, node, "synthetic-session", b"synthetic")
        async with app.app.router.lifespan_context(app.app):
            async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app),
                    headers={"Authorization": "Bearer synthetic"}) as http:
                connection = streamable_http_client("http://127.0.0.1:18743/mcp", http_client=http)
                async with Client(connection, mode="auto") as client:
                    result = await client.call_tool("lighthouse_submit_message", {"message": payload})
        self.assertTrue(result.is_error)
        self.assertEqual(json.loads(result.content[0].text), {
            "error": "Communication could not be confirmed", "outcome_unknown": True,
        })
        prepare.assert_not_awaited()
        self.assertEqual(send.await_count, 2)
        first, second = (call.args[0] for call in send.await_args_list)
        self.assertEqual(first.SerializeToString(), second.SerializeToString())
        self.assertEqual(read_message(first.message), offer.message)

    def test_callback_refuses_unsafe_url_forms(self):
        for url in ("http://callbacks.example.com/path", "https://a@callbacks.example.com/path",
                    "https://127.0.0.1/path", "https://callbacks.example.com:444/path",
                    "https://callbacks.example.com/path#fragment"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                webhook._destination(url)
