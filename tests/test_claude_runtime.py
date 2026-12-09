"""Verify the Claude adapter boundary without SDK, credentials, or model calls."""

import asyncio
from dataclasses import replace
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import grpc
from lighthouse.node.messaging.v1 import messaging_pb2 as messages

from src.backend.domain.communication import DeliveryDisposition
from src.backend.infrastructure.adapters import claude_runtime as runtime
from src.backend.services.api.communication_wire import write_offer
from tests import test_claude_context as helpers


class ClaudeRuntimeTests(unittest.IsolatedAsyncioTestCase):
    """Exercise the retry, authority and heartbeat decisions through native adapter code."""

    async def asyncSetUp(self):
        """Build only synthetic input, configuration and retained context values."""
        self.case = helpers.ClaudeContextTests()
        self.case.setUp()
        self.sdk = SimpleNamespace()
        self.host = SimpleNamespace(query=AsyncMock(), interrupt=AsyncMock())
        self.config = SimpleNamespace(workspace="scratch", session_uid=self.case.session, task_timeout_seconds=300.0,
                                      work=None)
        self.gateway = runtime.ClaudeGateway(self.sdk, self.host, self.config, self.case.session,
                                           asyncio.get_running_loop())

    async def test_evidence_only_reoffer_never_queries(self):
        """Exact positive evidence settles; absent, conflicting or unavailable history never queries."""
        retry = replace(self.case.offer, offer_count=2, disposition=DeliveryDisposition.EVIDENCE_ONLY)
        for rows in ([self.case.row()], [], [self.case.row(session_id="wrong")], OSError()):
            with self.subTest(rows=rows):
                self.sdk.get_session_messages = (
                    Mock(side_effect=rows) if isinstance(rows, OSError) else Mock(return_value=rows)
                )
                receipt = await self.gateway._accept(retry)
                if isinstance(rows, list) and rows and rows[0].session_id == self.case.session:
                    self.assertEqual(receipt.correlation_uid, self.case.offer.correlation_uid)
                else:
                    self.assertIsNone(receipt)
        self.host.query.assert_not_awaited()

    async def test_new_input_retry_uses_exact_text_and_wrong_context_freezes_loop(self):
        """A terminal result for another session cannot attest to the requested input."""
        self.sdk.get_session_messages = Mock(return_value=[self.case.row()])
        with patch.object(runtime, "_turn", AsyncMock(return_value=SimpleNamespace(session_id="wrong"))) as turn:
            retry = replace(self.case.offer, offer_count=2)
            self.assertIsNone(await self.gateway._accept(retry))
        turn.assert_awaited_once_with(self.sdk, self.host, runtime.input_text(retry), timeout=300.0)
        self.sdk.get_session_messages.assert_not_called()
        self.assertFalse(self.gateway.reusable)

    async def test_resume_missing_context_never_polls(self):
        """Refuse even a syntactically correct configured UUID if the SDK cannot find it."""
        self.sdk.get_session_info = Mock(return_value=None)
        self.sdk.ClaudeSDKClient = Mock(return_value=SimpleNamespace(connect=AsyncMock(), disconnect=AsyncMock()))
        with patch.object(runtime, "_options"), patch.object(runtime, "_poll", AsyncMock()) as poll:
            with self.assertRaisesRegex(RuntimeError, "could not be verified"):
                await runtime._serve(self.sdk, Mock(), "synthetic", self.config, "synthetic-api")
        poll.assert_not_awaited()
        self.sdk.ClaudeSDKClient.return_value.connect.assert_not_awaited()

    async def test_heartbeat_renews_while_gateway_waits_for_sdk(self):
        """The same event loop can renew while the native synchronous boundary awaits SDK."""
        entered, release, renewed = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def turn(*_args, **_kwargs):
            entered.set()
            await release.wait()
            return SimpleNamespace(session_id=self.case.session, is_error=False)

        async def renew(_token):
            self.assertTrue(entered.is_set())
            self.assertFalse(release.is_set())
            renewed.set()
            await release.wait()

        async def sleep(_seconds):
            await entered.wait()

        self.sdk.get_session_messages = Mock(return_value=[self.case.row()])
        client = SimpleNamespace(heartbeat=AsyncMock(side_effect=renew))
        with patch.object(runtime, "_turn", side_effect=turn), patch.object(runtime.asyncio, "sleep", side_effect=sleep):
            delivery = asyncio.create_task(asyncio.to_thread(runtime.deliver_to_host, self.case.offer, self.gateway))
            heartbeat = asyncio.create_task(runtime._heartbeat(client, "synthetic"))
            try:
                await asyncio.wait_for(renewed.wait(), 2)
            finally:
                heartbeat.cancel()
                release.set()
                await asyncio.gather(heartbeat, return_exceptions=True)
            self.assertEqual((await delivery).message_uid, self.case.offer.message.uid)

    async def test_poll_confirms_while_busy_but_a_denial_cannot_release_the_turn(self):
        """No overlapping Node claim, even when confirmation did not succeed."""
        release, observed = asyncio.Event(), asyncio.Event()
        self.sdk.get_session_messages = Mock(return_value=[self.case.row()])
        client = runtime.RuntimeNodeClient(Mock())
        rolled_back = grpc.aio.AioRpcError(grpc.StatusCode.UNAVAILABLE, (), (("lighthouse-claim-rolled-back", "true"),))
        claim = client._messages.TakeNext = AsyncMock(side_effect=[
            rolled_back, messages.TakeNextResponse(offer=write_offer(self.case.offer)), StopAsyncIteration(),
        ])
        outcomes = client._messages.ReportOutcome = AsyncMock()
        client.report_observation = AsyncMock()

        async def turn(*_args, **_kwargs):
            await release.wait()
            return SimpleNamespace(session_id=self.case.session, is_error=False)

        async def confirm(message_uid, correlation_uid, token):
            self.assertFalse(release.is_set())
            self.assertEqual((message_uid, correlation_uid, token),
                             (str(self.case.offer.message.uid), str(self.case.offer.correlation_uid), "synthetic"))
            observed.set()
            return False

        client.confirm_delivery = AsyncMock(side_effect=confirm)
        with patch.object(runtime, "_turn", side_effect=turn), patch("builtins.print"):
            poll = asyncio.create_task(runtime._poll(client, "synthetic", self.gateway, "context"))
            try:
                await asyncio.wait_for(observed.wait(), 2)
                self.assertEqual(claim.await_count, 2)
                self.assertTrue(any(call.args[1] is runtime.OperationalState.BUSY
                                    for call in client.report_observation.await_args_list))
                self.assertFalse(poll.done())
            finally:
                release.set()
                result = await asyncio.gather(poll, return_exceptions=True)
        self.assertIsInstance(result[0], StopAsyncIteration)
        self.assertEqual(claim.await_count, 3)
        outcomes.assert_not_awaited()

    async def test_early_window_expiry_allows_terminal_fallback(self):
        """A later NEW_INPUT queries once, then settles even after the early window."""
        finished, release = asyncio.Event(), asyncio.Event()
        loop = asyncio.get_running_loop()

        def scan(*_args, **_kwargs):
            loop.call_soon_threadsafe(finished.set)
            return [self.case.row()] if release.is_set() else []

        async def responses():
            await release.wait()
            yield SimpleNamespace(session_id=self.case.session, is_error=False)

        retry = replace(self.case.offer, offer_count=2)
        self.sdk.ResultMessage = SimpleNamespace
        self.host.receive_response = responses
        self.sdk.get_session_messages = Mock(side_effect=scan)
        with (patch.object(runtime, "_EARLY_WINDOW", 0.04),
              patch.object(runtime, "_HISTORY_INTERVAL", 0.01)):
            accepted = asyncio.create_task(self.gateway._accept(retry))
            try:
                await asyncio.wait_for(finished.wait(), 1)
                await asyncio.sleep(0.05)
                self.assertFalse(accepted.done())
            finally:
                release.set()
                receipt = await accepted
        self.assertEqual(receipt.correlation_uid, self.case.offer.correlation_uid)
        self.host.query.assert_awaited_once_with(runtime.input_text(retry))
        self.assertFalse(await self.gateway.settle())

    async def test_cancel_before_acceptance_discards_one_late_history_read(self):
        """A read blocked beyond the caller's window cannot create more scans or publish."""
        started, receiver_finished = asyncio.Event(), asyncio.Event()
        allow_history = Event()
        loop = asyncio.get_running_loop()

        def scan(*_args, **_kwargs):
            loop.call_soon_threadsafe(started.set)
            allow_history.wait(2)
            return [self.case.row()]

        async def turn(*_args, **_kwargs):
            try:
                await asyncio.Future()
            finally:
                receiver_finished.set()

        self.sdk.get_session_messages = Mock(side_effect=scan)
        with patch.object(runtime, "_turn", side_effect=turn), patch.object(
            runtime, "_EARLY_WINDOW", 0.15
        ), patch.object(runtime, "_HISTORY_INTERVAL", 0.01):
            acceptance = asyncio.create_task(self.gateway._accept(self.case.offer))
            try:
                await asyncio.wait_for(started.wait(), 1)
                await asyncio.sleep(0.16)
                self.sdk.get_session_messages.assert_called_once()
                await self.gateway.close()
            finally:
                allow_history.set()
                await asyncio.gather(acceptance, return_exceptions=True)
        self.assertTrue(acceptance.cancelled())
        self.assertTrue(receiver_finished.is_set())
        self.assertFalse(self.gateway.reusable)
        self.assertIsNone(await self.gateway._accept(replace(self.case.offer, offer_count=2, disposition=DeliveryDisposition.EVIDENCE_ONLY)))
        self.host.interrupt.assert_awaited_once()

    async def test_failure_or_cancellation_after_acceptance_never_requeries(self):
        """Keep positive evidence independent from subsequent work failure or shutdown."""
        for cancel in (False, True):
            with self.subTest(cancel=cancel):
                await self.asyncSetUp()
                release = asyncio.Event()
                self.sdk.get_session_messages = Mock(return_value=[self.case.row()])

                async def turn(*_args, **_kwargs):
                    await release.wait()
                    return SimpleNamespace(session_id=self.case.session, is_error=True)

                with patch.object(runtime, "_turn", side_effect=turn) as query:
                    try:
                        receipt = await self.gateway._accept(self.case.offer)
                        self.assertEqual(receipt.message_uid, self.case.offer.message.uid)
                        if cancel:
                            await self.gateway.close()
                            self.host.interrupt.assert_awaited_once()
                        else:
                            release.set()
                            await self.gateway.settle()
                        self.assertFalse(self.gateway.reusable)
                        self.assertIsNone(await self.gateway._accept(self.case.offer))
                        query.assert_awaited_once()
                    finally:
                        await self.gateway.close()

    def test_only_six_tools_enabled(self):
        """Keep host tools off, do not authorize arbitrary MCP servers, and avoid default settings."""
        config = SimpleNamespace(workspace="scratch", session_uid=None, model="test",
                                 home="private-profile", max_budget_usd=0.1, max_turns=3)
        sdk = SimpleNamespace(ClaudeAgentOptions=lambda **values: values)
        options = runtime._options(sdk, config, "synthetic-api", "fixture-server")
        self.assertEqual(options["max_turns"], 3)
        self.assertEqual(options["tools"], [])
        self.assertEqual(options["setting_sources"], [])
        self.assertIs(options["strict_mcp_config"], True)
        self.assertEqual(options["permission_mode"], "dontAsk")
        self.assertEqual(len(options["allowed_tools"]), 6)
        self.assertTrue(all(name.startswith("mcp__lighthouse__") for name in options["allowed_tools"]))
        self.assertEqual(list(options["mcp_servers"]), ["lighthouse"])

    async def test_work_limit_settlement_keeps_only_proved_context_reusable(self):
        """Exercise terminal handling through the gateway and confirm that it never replays."""
        for subtype, reason, quiet, deferred, reusable in (
            ("error_max_turns", "max_turns", True, None, True),
            ("error_max_turns", "max_turns", False, None, False),
            ("error_max_turns", "max_turns", True, object(), False),
            ("error_max_turns", None, True, None, False),
            ("error_max_budget_usd", "budget_exhausted", True, None, False),
            ("error_during_execution", "aborted_tools", True, None, False),
        ):
            with self.subTest(subtype=subtype, reason=reason, quiet=quiet, deferred=bool(deferred)):
                await self.asyncSetUp()
                self.gateway.work = SimpleNamespace(quiet=quiet, turn_open=False)
                self.sdk.get_session_messages = Mock(return_value=[self.case.row()])
                result = SimpleNamespace(session_id=self.case.session, is_error=True, subtype=subtype,
                                         terminal_reason=reason, deferred_tool_use=deferred)
                with patch.object(runtime, "_turn", AsyncMock(return_value=result)) as query, patch("builtins.print"):
                    receipt = await self.gateway._accept(self.case.offer)
                    self.assertEqual(receipt.message_uid, self.case.offer.message.uid)
                    self.assertEqual(self.gateway.reusable, reusable)
                    self.assertFalse(self.gateway.work.turn_open)
                    query.assert_awaited_once()
                    if reusable:
                        await self.gateway._accept(replace(self.case.offer, disposition=DeliveryDisposition.EVIDENCE_ONLY))
                        self.assertEqual(query.await_count, 1)
                        await self.gateway._accept(self.case.offer)
                        self.assertEqual(query.await_count, 2)
                    else:
                        self.assertIsNone(await self.gateway._accept(self.case.offer))
                        query.assert_awaited_once()
                await self.gateway.close()
