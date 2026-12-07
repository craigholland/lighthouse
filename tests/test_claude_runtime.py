"""Verify the Claude adapter boundary without SDK, credentials, or model calls."""

import asyncio
from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from src.backend.infrastructure.adapters import claude_runtime as runtime
from tests import test_claude_context as helpers


class ClaudeRuntimeTests(unittest.IsolatedAsyncioTestCase):
    """Exercise the retry, authority and heartbeat decisions through native adapter code."""

    async def asyncSetUp(self):
        """Build only synthetic input, configuration and retained context values."""
        self.case = helpers.ClaudeContextTests()
        self.case.setUp()
        self.sdk = SimpleNamespace()
        self.host = SimpleNamespace(query=AsyncMock())
        self.config = SimpleNamespace(workspace="scratch", session_uid=self.case.session)
        self.gateway = runtime.ClaudeGateway(self.sdk, self.host, self.config, self.case.session,
                                           asyncio.get_running_loop())

    async def test_every_reoffer_is_history_only(self):
        """Exact positive evidence settles; absent, conflicting or unavailable history never queries."""
        retry = replace(self.case.offer, offer_count=2)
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

    async def test_first_offer_uses_exact_text_and_wrong_context_freezes_loop(self):
        """A terminal result for another session cannot attest to the requested input."""
        self.sdk.get_session_messages = Mock(return_value=[self.case.row()])
        with patch.object(runtime, "_turn", AsyncMock(return_value=SimpleNamespace(session_id="wrong"))) as turn:
            self.assertIsNone(await self.gateway._accept(self.case.offer))
        turn.assert_awaited_once_with(self.sdk, self.host, runtime.input_text(self.case.offer))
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

        async def turn(*_args):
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

    def test_only_six_tools_enabled(self):
        """Keep host tools off, do not authorize arbitrary MCP servers, and avoid default settings."""
        config = SimpleNamespace(workspace="scratch", session_uid=None, model="test",
                                 home="private-profile", max_budget_usd=0.1)
        sdk = SimpleNamespace(ClaudeAgentOptions=lambda **values: values)
        options = runtime._options(sdk, config, "synthetic-api", "fixture-server")
        self.assertEqual(options["tools"], [])
        self.assertEqual(options["setting_sources"], [])
        self.assertIs(options["strict_mcp_config"], True)
        self.assertEqual(options["permission_mode"], "dontAsk")
        self.assertEqual(len(options["allowed_tools"]), 6)
        self.assertTrue(all(name.startswith("mcp__lighthouse__") for name in options["allowed_tools"]))
        self.assertEqual(list(options["mcp_servers"]), ["lighthouse"])
