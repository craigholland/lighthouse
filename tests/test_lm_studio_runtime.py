"""Check LM Studio continuation and turn boundaries without a running model."""

from contextlib import asynccontextmanager
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

import grpc
import httpx2 as httpx
from lighthouse.common.v1 import communication_pb2 as wire
from lighthouse.node.messaging.v1 import messaging_pb2 as messages
from mcp.types import CallToolResult, TextContent, Tool

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.messaging import ContextUnavailable
from src.backend.infrastructure.adapters import lm_studio_runtime as lm
from src.backend.infrastructure.adapters.lm_studio_context import (
    Checkpoint, InFlight, checkpoint_writer, offer_input,
)


def response(uid, *items):
    """Return the minimum Responses shape used by the adapter."""
    return httpx.Response(200, json={"id": uid, "status": "completed", "output": list(items)})


def mcp_result(value, *, error=False):
    """Return a synthetic result in the bridge's real JSON text shape."""
    return CallToolResult(content=[TextContent(type="text", text=json.dumps(value))], is_error=error)


def call(name, uid, arguments):
    """Build one synthetic LM function call."""
    return {"type": "function_call", "name": name, "call_id": uid, "arguments": json.dumps(arguments)}


class CheckpointTests(unittest.TestCase):
    """Use a private temporary directory and the installed host lock."""

    def test_checkpoint_writer_survives_replace_and_refuses_dirty_restart(self):
        """Another writer is refused even after checkpoint inode replacement."""
        with TemporaryDirectory() as directory:
            path = Path(directory) / "checkpoint.json"
            binding = (str(uuid4()), "fixture", "http://127.0.0.1:1234/v1/responses")
            with checkpoint_writer(path) as checkpoint:
                with self.assertRaises(ContextUnavailable):
                    checkpoint.open(*binding, initialize=False)
                first = checkpoint.open(*binding, initialize=True)
                marked = checkpoint.begin(first, InFlight("bootstrap"))
                with self.assertRaises(ContextUnavailable), checkpoint_writer(path):
                    self.fail("The sibling lock admitted a second writer")
                saved = checkpoint.complete(marked, "resp_initial")
            with checkpoint_writer(path) as checkpoint:
                context = checkpoint.open(*binding, initialize=False)
                self.assertEqual(context, saved)
                self.assertEqual(context.reference, first.reference)
                with self.assertRaises(ContextUnavailable):
                    checkpoint.open(binding[0], "changed-model", binding[2], initialize=False)
                checkpoint.begin(context, InFlight("resume"))
            with checkpoint_writer(path) as checkpoint:
                with self.assertRaisesRegex(ContextUnavailable, "uncertain"):
                    checkpoint.open(*binding, initialize=False)

    def test_loopback_origin_cannot_redirect_initial_request(self):
        """Reject public, ambiguous and non-root origins before authority setup."""
        self.assertEqual(lm.local_endpoint("http://127.0.0.1:1234"), "http://127.0.0.1:1234/v1/responses")
        for value in ("http://example.com:1234", "http://127.0.0.1:1234/other",
                      "http://user@127.0.0.1:1234", "http://127.0.0.1:1234?q=x", "https://127.0.0.1:1234"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                lm.local_endpoint(value)


class TurnTests(unittest.IsolatedAsyncioTestCase):
    """Drive the real turn/checkpoint loop with test-only HTTP and tool results."""

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "checkpoint.json"
        self.config = lm.Configuration(str(uuid4()), "localhost:50052", self.path, self.path,
                                       lm.local_endpoint("http://127.0.0.1:1234"), "fixture", self.path, True)
        self.offer = wire.DeliveryOffer(message=wire.Message(
            uid=str(uuid4()), project_uid=str(uuid4()), content="fixture message",
            sender=wire.Participant(owner={}),
            recipient=wire.Participant(project_role_uid=str(uuid4()))),
            correlation_uid=str(uuid4()), offer_count=2,
            disposition=wire.DELIVERY_DISPOSITION_NEW_INPUT)
        self.marker, _ = offer_input(self.offer)
        self.arguments = {"message_uid": self.marker.message_uid, "correlation_uid": self.marker.correlation_uid}
        self.tools = [{"type": "function", "name": lm._READ, "parameters": {
            "properties": dict.fromkeys(self.arguments, {}), "required": list(self.arguments),
        }}]

    async def prepared_case(self):
        """Build public model tools and one complete synthetic Node candidate."""
        draft = {"project_uid": self.offer.message.project_uid, "recipient": {"owner": {}},
                 "reply_to_uid": self.marker.message_uid, "content": "fixture reply"}
        candidate = {**draft, "uid": str(uuid4()), "created_datetime": "2026-12-08T18:00:00.123456Z",
                     "sender": {"project_role_uid": self.offer.message.recipient.project_role_uid}}
        mcp = SimpleNamespace(list_tools=AsyncMock(return_value=SimpleNamespace(
            tools=[Tool(name=name, inputSchema={"type": "object", "properties": {"draft": {}},
                                               "required": ["draft"]})
                   for name in lm._TOOL_NAMES], next_cursor=None)), call_tool=AsyncMock())
        tools = await lm.functions(mcp)
        self.assertEqual({tool["name"] for tool in tools},
                         (lm._TOOL_NAMES - {lm._SUBMIT}) | {lm._SUBMIT_PREPARED})
        submit = next(tool["parameters"] for tool in tools if tool["name"] == lm._SUBMIT_PREPARED)
        self.assertEqual(set(submit["properties"]), {"message_uid"})
        self.assertEqual(submit["required"], ["message_uid"])
        self.assertFalse(submit["additionalProperties"])
        return draft, candidate, mcp, tools

    def initial(self, checkpoint):
        """Save a completed synthetic bootstrap before testing an offer."""
        first = checkpoint.open(self.config.runtime_uid, self.config.model, self.config.endpoint, initialize=True)
        return checkpoint.complete(checkpoint.begin(first, InFlight("bootstrap")), "resp_prior")

    async def test_evidence_only_or_unknown_offer_never_starts_host_input(self):
        """Guard before any checkpoint mutation, continuation request or tool call."""
        for disposition in (wire.DELIVERY_DISPOSITION_EVIDENCE_ONLY, 0, 99):
            with self.subTest(disposition=disposition):
                offer = wire.DeliveryOffer()
                offer.CopyFrom(self.offer)
                offer.disposition = disposition
                checkpoint, http, mcp, client = Mock(), Mock(), Mock(), Mock()
                with self.assertRaisesRegex(ContextUnavailable, "does not replay"):
                    await lm.accept_offer(checkpoint, None, offer, http, mcp, self.config, [], client, "fixture")
                self.assertFalse(checkpoint.mock_calls or http.mock_calls or mcp.mock_calls or client.mock_calls)

    async def test_original_tool_call_result_and_checkpoint_before_confirmation(self):
        """READ dispatch is explicit; host DELIVERED follows the final saved response."""
        sent = []
        replies = iter((response("resp_tool", call(lm._READ, "call_exact", self.arguments)),
                        response("resp_final", {"type": "message", "status": "completed", "content": [{"type": "output_text", "text": "done"}]})))

        def handle(request):
            sent.append(json.loads(request.content))
            marker = json.loads(self.path.read_text())["in_flight"]
            self.assertEqual(marker["correlation_uid"], self.offer.correlation_uid)
            return next(replies)

        async def confirm(message_uid, correlation_uid, _token):
            self.assertEqual((message_uid, correlation_uid), (self.offer.message.uid, self.offer.correlation_uid))
            context = json.loads(self.path.read_text())
            self.assertIsNone(context["in_flight"])
            self.assertEqual(context["previous_response_id"], "resp_final")
            return True

        mcp = SimpleNamespace(call_tool=AsyncMock(return_value=CallToolResult(
            content=[TextContent(type="text", text='{"read":true}')], is_error=False)))
        client = SimpleNamespace(confirm_delivery=AsyncMock(side_effect=confirm))
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
            with checkpoint_writer(self.path) as checkpoint:
                context = self.initial(checkpoint)
                new = await lm.accept_offer(checkpoint, context, self.offer, http, mcp,
                                            self.config, self.tools, client, "fixture-token")
        self.assertEqual(new.reference, context.reference)
        self.assertEqual(sent[0]["previous_response_id"], "resp_prior")
        self.assertNotIn("offer_count", sent[0]["input"])
        self.assertNotIn("fixture-token", str(sent))
        self.assertEqual(sent[1]["previous_response_id"], "resp_tool")
        self.assertEqual(sent[1]["input"], [
            {"type": "function_call_output", "call_id": "call_exact", "output": '{"read":true}'},
        ])
        mcp.call_tool.assert_awaited_once_with(lm._READ, self.arguments)
        client.confirm_delivery.assert_awaited_once()

    async def test_unconfirmed_host_receipt_stops_before_next_claim(self):
        """Retain completed context and READ evidence, then stop on failed confirmation."""
        final = {"type": "message", "content": [{"type": "output_text", "text": "done"}]}
        replies = iter((response("resp_resumed", final),
                        response("resp_read", call(lm._READ, "read_exact", self.arguments)),
                        response("resp_final", final)))
        requests, journal = [], []

        def handle(request):
            requests.append(json.loads(request.content))
            return next(replies)

        async def execute(name, args):
            journal.append((name, deepcopy(args)))
            return mcp_result({"read": True})

        async def confirm(message_uid, correlation_uid, _token):
            self.assertEqual((message_uid, correlation_uid),
                             (self.offer.message.uid, self.offer.correlation_uid))
            state = json.loads(self.path.read_text())
            self.assertEqual(state["previous_response_id"], "resp_final")
            self.assertIsNone(state["in_flight"])
            return False

        @asynccontextmanager
        async def fake_stdio(_params):
            yield None, None

        @asynccontextmanager
        async def fake_session(*_):
            yield mcp

        mcp = SimpleNamespace(initialize=AsyncMock(), list_tools=AsyncMock(return_value=SimpleNamespace(
            tools=[Tool(name=name, inputSchema=self.tools[0]["parameters"] if name == lm._READ
                        else {"type": "object"}) for name in lm._TOOL_NAMES], next_cursor=None)),
            call_tool=AsyncMock(side_effect=execute))
        client = lm.RuntimeNodeClient(Mock())
        rolled_back = grpc.aio.AioRpcError(grpc.StatusCode.UNAVAILABLE, (), (("lighthouse-claim-rolled-back", "true"),))
        claim = client._messages.TakeNext = AsyncMock(side_effect=[
            rolled_back, messages.TakeNextResponse(offer=self.offer),
            AssertionError("Claimed new work after failed confirmation"),
        ])
        client.confirm_delivery = AsyncMock(side_effect=confirm)
        http = httpx.AsyncClient(transport=httpx.MockTransport(handle))
        with (checkpoint_writer(self.path) as checkpoint,
              patch.object(lm.httpx, "AsyncClient", Mock(return_value=http)),
              patch.object(lm, "stdio_client", fake_stdio), patch.object(lm, "ClientSession", fake_session)):
            context = self.initial(checkpoint)
            with self.assertRaisesRegex(ContextUnavailable, error_messages.LM_CONFIRM_UNAVAILABLE):
                await lm.serve(checkpoint, context, self.config, client, "fixture-token")
            retained = checkpoint.open(self.config.runtime_uid, self.config.model, self.config.endpoint,
                                       initialize=False)
        self.assertEqual(retained.reference, context.reference)
        self.assertEqual(retained.previous_response_id, "resp_final")
        self.assertEqual(journal, [(lm._READ, self.arguments)])
        self.assertEqual(len(requests), 3)
        self.assertEqual(claim.await_count, 2)
        client.confirm_delivery.assert_awaited_once()

    async def test_repeated_call_is_not_executed_again(self):
        """A repeated call ID stops the turn at the private marker."""
        dispatched = call(lm._READ, "call_same", self.arguments)
        replies = iter((response("resp_tool1", dispatched), response("resp_tool2", dispatched)))
        mcp = SimpleNamespace(call_tool=AsyncMock(return_value=CallToolResult(
            content=[TextContent(type="text", text="{}")], is_error=False)))
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: next(replies))) as http:
            with self.assertRaises(ContextUnavailable):
                await lm.turn(http, mcp, self.config, self.marker, "fixture", "resp_prior", self.tools)
        mcp.call_tool.assert_awaited_once()

    async def test_tool_side_effect_survives_checkpoint_failure_without_replay(self):
        """If actual READ-like evidence exists, a final save failure cannot undo it."""
        replies = iter((response("resp_tool", call(lm._READ, "call_exact", self.arguments)),
                        response("resp_final", {"type": "message", "content": [{"type": "output_text", "text": "done"}]})))
        journal = []

        async def execute(name, args):
            journal.append((name, args))
            return CallToolResult(content=[TextContent(type="text", text="{}")], is_error=False)

        mcp = SimpleNamespace(call_tool=AsyncMock(side_effect=execute))
        client = SimpleNamespace(confirm_delivery=AsyncMock())
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: next(replies))) as http:
            with checkpoint_writer(self.path) as checkpoint:
                context = self.initial(checkpoint)
                original = Checkpoint.save

                def fail_final(target, state):
                    if state.previous_response_id == "resp_final":
                        raise OSError("synthetic checkpoint write fault")
                    original(target, state)

                with patch.object(Checkpoint, "save", fail_final), self.assertRaises(OSError):
                    await lm.accept_offer(checkpoint, context, self.offer, http, mcp, self.config,
                                          self.tools, client, "fixture-token")
            with checkpoint_writer(self.path) as checkpoint:
                with self.assertRaisesRegex(ContextUnavailable, "uncertain"):
                    checkpoint.open(self.config.runtime_uid, self.config.model, self.config.endpoint,
                                    initialize=False)
        self.assertEqual(journal, [(lm._READ, self.arguments)])
        client.confirm_delivery.assert_not_awaited()

    async def test_prepared_reply_survives_final_checkpoint_failure(self):
        """A successful remote Submit survives a failed local save without replay."""
        draft, candidate, mcp, tools = await self.prepared_case()
        reference = {"message_uid": candidate["uid"]}
        accepted, requests = [], []
        receipt = {"envelope": {"message": candidate, "status": "PENDING"}}
        replies = iter((
            response("resp_prepare", call(lm._PREPARE, "prepare", {"draft": draft})),
            response("resp_submit", call(lm._SUBMIT_PREPARED, "submit", reference)),
            response("resp_final", {"type": "message", "content": [{"type": "output_text", "text": "done"}]}),
        ))

        def handle(request):
            requests.append(json.loads(request.content))
            return next(replies)

        async def execute(name, args):
            if name == lm._PREPARE:
                return mcp_result({"message": candidate})
            self.assertEqual((name, args), (lm._SUBMIT, {"message": candidate}))
            # This fake Node journal is external to the local checkpoint write.
            accepted.append(deepcopy(args["message"]))
            return mcp_result(receipt)

        mcp.call_tool.side_effect = execute
        client = SimpleNamespace(confirm_delivery=AsyncMock())
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
            with checkpoint_writer(self.path) as checkpoint:
                context = self.initial(checkpoint)
                original = Checkpoint.save

                def fail_final(target, state):
                    if state.previous_response_id == "resp_final":
                        self.assertEqual(accepted, [candidate])
                        raise OSError("synthetic final checkpoint write fault")
                    original(target, state)

                with patch.object(Checkpoint, "save", fail_final), self.assertRaisesRegex(OSError, "synthetic final"):
                    await lm.accept_offer(checkpoint, context, self.offer, http, mcp,
                                          self.config, tools, client, "fixture-token")
            state = json.loads(self.path.read_text())
            self.assertEqual(state["previous_response_id"], "resp_prior")
            self.assertEqual(state["in_flight"], {"kind": "message", **self.arguments})
            with checkpoint_writer(self.path) as checkpoint:
                with self.assertRaisesRegex(ContextUnavailable, "uncertain"):
                    checkpoint.open(self.config.runtime_uid, self.config.model, self.config.endpoint,
                                    initialize=False)
        self.assertEqual(accepted, [candidate])
        self.assertEqual([args.args for args in mcp.call_tool.await_args_list],
                         [(lm._PREPARE, {"draft": draft}), (lm._SUBMIT, {"message": candidate})])
        self.assertEqual(len(requests), 3)
        self.assertEqual(json.loads(requests[2]["input"][0]["output"]), receipt)
        client.confirm_delivery.assert_not_awaited()

    async def test_submit_reference_forwards_exact_prepared_message_even_on_repeat(self):
        """Submit only on explicit selection and retain an isolated copy for exact repeats."""
        draft, candidate, mcp, tools = await self.prepared_case()
        reference = {"message_uid": candidate["uid"]}
        replies = iter((
            response("resp_prepare", call(lm._PREPARE, "prepare", {"draft": draft})),
            response("resp_submit", call(lm._SUBMIT_PREPARED, "submit", reference),
                     call(lm._SUBMIT_PREPARED, "repeat", reference)),
            response("resp_final", {"type": "message", "content": [{"type": "output_text", "text": "done"}]}),
        ))
        dispatched, requests = [], []

        def handle(request):
            requests.append(json.loads(request.content))
            return next(replies)

        async def execute(name, args):
            dispatched.append((name, deepcopy(args)))
            if name == lm._PREPARE:
                return mcp_result({"message": candidate})
            # An SDK consumer must not be able to mutate the retained candidate.
            args["message"]["recipient"].clear()
            return mcp_result({"message": candidate})

        mcp.call_tool.side_effect = execute
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
            self.assertEqual(await lm.turn(http, mcp, self.config, self.marker, "fixture", None, tools),
                             "resp_final")
        self.assertEqual(dispatched, [(lm._PREPARE, {"draft": draft}),
                                      (lm._SUBMIT, {"message": candidate}),
                                      (lm._SUBMIT, {"message": candidate})])
        self.assertEqual(json.loads(requests[1]["input"][0]["output"]), {"message": candidate})
        self.assertEqual([item["call_id"] for item in requests[2]["input"]], ["submit", "repeat"])

    async def test_unknown_failed_and_expired_prepare_references_do_not_dispatch(self):
        """A reference can resolve only a successful Prepare from the same turn."""
        draft, candidate, mcp, tools = await self.prepared_case()
        reference = {"message_uid": candidate["uid"]}
        finished = {"type": "message", "content": [{"type": "output_text", "text": "done"}]}
        replies = iter((
            response("resp_prepare", call(lm._PREPARE, "prepare", {"draft": draft}),
                     call(lm._SUBMIT_PREPARED, "unknown", {"message_uid": str(uuid4())})),
            response("resp_first_final", finished),
            response("resp_expired", call(lm._SUBMIT_PREPARED, "expired", reference),
                     call(lm._PREPARE, "rejected_prepare", {"draft": draft}),
                     call(lm._SUBMIT_PREPARED, "failed_candidate", reference)),
            response("resp_second_final", finished),
        ))
        requests = []

        def handle(request):
            requests.append(json.loads(request.content))
            return next(replies)

        mcp.call_tool.side_effect = [mcp_result({"message": candidate}),
                                    mcp_result({"message": candidate}, error=True)]
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
            first = await lm.turn(http, mcp, self.config, self.marker, "first", None, tools)
            await lm.turn(http, mcp, self.config, self.marker, "second", first, tools)
        self.assertEqual([args.args for args in mcp.call_tool.await_args_list],
                         [(lm._PREPARE, {"draft": draft})] * 2)
        for request, call_ids in ((requests[1], {"unknown"}), (requests[3], {"expired", "failed_candidate"})):
            matching = {item["call_id"]: json.loads(item["output"]) for item in request["input"]
                        if item["call_id"] in call_ids}
            self.assertEqual(matching, dict.fromkeys(call_ids, {"error": error_messages.COMM_NOT_FOUND}))

    async def test_model_cannot_dispatch_raw_submit_or_override_a_reference(self):
        """Reject the shared Submit name and extra fields before dispatch."""
        _, candidate, mcp, tools = await self.prepared_case()
        for name, arguments in (
            (lm._SUBMIT, {"message": candidate}),
            (lm._SUBMIT_PREPARED, {"message_uid": candidate["uid"], "message": candidate}),
            (lm._SUBMIT_PREPARED, {}),
        ):
            with self.subTest(name=name, keys=list(arguments)):
                reply = response("resp_tool", call(name, "rejected", arguments))
                async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: reply)) as http:
                    with self.assertRaises(ContextUnavailable):
                        await lm.turn(http, mcp, self.config, self.marker, "fixture", None, tools)
        mcp.call_tool.assert_not_awaited()

    async def test_uncertain_prepared_submit_stops_turn_before_next_call_or_confirmation(self):
        """Uncertain Submit leaves the original marker and never continues or replays."""
        draft, candidate, mcp, tools = await self.prepared_case()
        reference = {"message_uid": candidate["uid"]}
        replies = iter((
            response("resp_prepare", call(lm._PREPARE, "prepare", {"draft": draft})),
            response("resp_submit", call(lm._SUBMIT_PREPARED, "submit", reference),
                     call(lm._SUBMIT_PREPARED, "do_not_repeat", reference)),
        ))
        mcp.call_tool.side_effect = [mcp_result({"message": candidate}),
                                    mcp_result({"outcome_unknown": True}, error=True)]
        client = SimpleNamespace(confirm_delivery=AsyncMock())
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: next(replies))) as http:
            with checkpoint_writer(self.path) as checkpoint:
                context = self.initial(checkpoint)
                with self.assertRaisesRegex(ContextUnavailable, error_messages.LM_TOOL_OUTCOME_UNKNOWN):
                    await lm.accept_offer(checkpoint, context, self.offer, http, mcp,
                                          self.config, tools, client, "fixture-token")
        state = json.loads(self.path.read_text())
        self.assertEqual(state["previous_response_id"], "resp_prior")
        self.assertEqual(state["in_flight"]["message_uid"], self.marker.message_uid)
        self.assertEqual([args.args for args in mcp.call_tool.await_args_list],
                         [(lm._PREPARE, {"draft": draft}), (lm._SUBMIT, {"message": candidate})])
        client.confirm_delivery.assert_not_awaited()

    async def test_rejected_resume_refuses_claim_without_fallback(self):
        """Use one prior-ID no-tools request; a rejected ID never claims Node work."""
        sent = []

        def handle(request):
            sent.append(json.loads(request.content))
            return httpx.Response(404)

        @asynccontextmanager
        async def fake_stdio(_params):
            yield None, None

        @asynccontextmanager
        async def fake_session(*_):
            yield mcp

        mcp = SimpleNamespace(initialize=AsyncMock(), list_tools=AsyncMock(return_value=SimpleNamespace(
            tools=[Tool(name=name, inputSchema={"type": "object"}) for name in lm._TOOL_NAMES],
            next_cursor=None)), call_tool=AsyncMock())
        client = SimpleNamespace(take_next=AsyncMock())
        http = httpx.AsyncClient(transport=httpx.MockTransport(handle))
        with (checkpoint_writer(self.path) as checkpoint,
              patch.object(lm.httpx, "AsyncClient", Mock(return_value=http)),
              patch.object(lm, "stdio_client", fake_stdio), patch.object(lm, "ClientSession", fake_session)):
            context = self.initial(checkpoint)
            with self.assertRaisesRegex(ContextUnavailable, "404"):
                await lm.serve(checkpoint, context, self.config, client, "fixture-token")
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0]["previous_response_id"], "resp_prior")
        self.assertNotIn("tools", sent[0])
        client.take_next.assert_not_awaited()
        mcp.call_tool.assert_not_awaited()
