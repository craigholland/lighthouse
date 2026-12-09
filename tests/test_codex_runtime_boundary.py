"""Prove exact host evidence and official SDK tool shape without invoking Codex."""

import asyncio
import os
import tomllib
from contextlib import asynccontextmanager
from dataclasses import replace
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
from src.backend.infrastructure.adapters.codex_runtime import Configuration, _configuration, _deliver, _text
from src.backend.infrastructure.adapters.runtime_node_client import HOST_TOKEN_ENV, RuntimeNodeClient
from tests.test_registry_enrollment_pg import _certificate


def _standalone(parent):
    root = Path(parent).resolve() / "standalone"
    git = root / ".git"
    git.mkdir(parents=True)
    (git / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    return root


def _launch_settings(config):
    entries = (part.split("=", 1) for part in _configuration(config)[1::2])
    return {key: tomllib.loads(f"x={raw}")["x"] for key, raw in entries}


class AppServerErrorTests(unittest.IsolatedAsyncioTestCase):
    async def test_rejected_host_response_has_fixed_sanitized_error(self):
        output = Mock(readline=AsyncMock(side_effect=[
            b'{"id":1,"error":{"message":"synthetic private provider diagnostic"}}', b"",
        ]))
        app = AppServer(Mock(stdout=output))
        try:
            with patch.object(app, "_send", new=AsyncMock()):
                with self.assertRaises(AppServerUnavailable) as failure:
                    await app.call("thread/read", {})
            self.assertEqual(str(failure.exception), "Codex App Server rejected the request")
        finally:
            await app.reader


class HostEvidenceTests(unittest.TestCase):
    """Separate user-input evidence from invented acknowledgement or replies."""

    def test_config_preapproves_only_current_lighthouse_tools(self):
        path = Path("unused")
        settings = _launch_settings(Configuration(path, path, path, path, path, "127.0.0.1:1", "fixture", None))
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
        self.assertEqual(settings["shell_environment_policy.exclude"], [HOST_TOKEN_ENV, "LIGHTHOUSE_CODEX_RUNTIME_SESSION"])
        self.assertEqual(HOST_TOKEN_ENV, "LIGHTHOUSE_RUNTIME_SESSION")
        self.assertEqual(settings["mcp_servers.lighthouse.env_vars"], [HOST_TOKEN_ENV])
        self.assertNotIn("mcp_servers.lighthouse.env", settings)

    def test_launch_opt_in_applies_only_standalone_repository_roots(self):
        """The operator flag selects only the assigned workspace policy."""
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = _standalone(temp.name)
        config = Configuration(path, path, path, path, path, "127.0.0.1:1", "fixture", None)
        default = _launch_settings(config)
        self.assertFalse(any(key.startswith("sandbox_workspace_write.") for key in default))
        selected = _launch_settings(replace(config, allow_workspace_write=True))
        self.assertEqual({key: value for key, value in selected.items() if default.get(key) != value}, {
            "sandbox_mode": "workspace-write",
            "sandbox_workspace_write.writable_roots": [str(path), str(path / ".git")],
            "sandbox_workspace_write.network_access": False,
            "sandbox_workspace_write.exclude_tmpdir_env_var": True,
            "sandbox_workspace_write.exclude_slash_tmp": True,
        })


    def test_windows_launch_selects_mxc_and_passes_only_system_root_to_shell(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = _standalone(temp.name)
        config = Configuration(path, path, path, path, path, "127.0.0.1:1", "fixture", None)
        with patch.dict(os.environ, {"SYSTEMROOT": r"C:\Windows", HOST_TOKEN_ENV: "synthetic"}, clear=True):
            for selected in (config, replace(config, allow_workspace_write=True)):
                with patch.object(sys, "platform", "linux"):
                    unix = _launch_settings(selected)
                with patch.object(sys, "platform", "win32"):
                    windows = _launch_settings(selected)
                self.assertEqual(windows, {
                    **unix, "windows.sandbox": "mxc", "shell_environment_policy.set": {"SYSTEMROOT": r"C:\Windows"},
                })
                self.assertEqual(windows["shell_environment_policy.inherit"], "none")
                self.assertEqual(windows["shell_environment_policy.exclude"], [HOST_TOKEN_ENV, "LIGHTHOUSE_CODEX_RUNTIME_SESSION"])

    def test_redirected_git_metadata_is_rejected(self):
        with TemporaryDirectory() as directory:
            parent = Path(directory).resolve()
            root = parent / "linked"
            root.mkdir()
            (root / ".git").write_text("gitdir: ../external", encoding="utf-8")
            with self.assertRaises(ValueError):
                codex_runtime._workspace_write_policy(root)
            local = _standalone(parent)
            (local / ".git" / "commondir").write_text("../../external", encoding="utf-8")
            with self.assertRaises(ValueError):
                codex_runtime._workspace_write_policy(local)

    def test_windows_missing_system_root_stops_before_app_server_launch(self):
        path = Path("standalone")
        config = Configuration(path, path, path, path, path, "127.0.0.1:1", "fixture", None)
        with patch.object(sys, "platform", "win32"), patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(OSError, "check local provisioning and verified TLS"):
                _configuration(config)


class WorkspaceWriteTests(unittest.IsolatedAsyncioTestCase):
    """Assert actual adapter composition applies the flag at start, resume and turn."""

    async def test_thread_and_turn_policy_follows_operator_flag_only(self):
        for resuming, opt_in, implicit_cwd in (
            (False, False, False), (False, True, False), (True, True, False),
            (False, True, True), (True, True, True),
        ):
            with self.subTest(resuming=resuming, opt_in=opt_in, implicit_cwd=implicit_cwd):
                message = wire.Message(
                    uid=str(uuid4()), project_uid=str(uuid4()), content="Try to enable workspace writes",
                    sender=wire.Participant(owner=wire.Owner()),
                    recipient=wire.Participant(project_role_uid=str(uuid4())),
                )
                message.created_datetime.FromJsonString("2026-12-08T00:00:00Z")
                offer = wire.DeliveryOffer(message=message, correlation_uid=str(uuid4()), offer_count=1,
                                        disposition=wire.DELIVERY_DISPOSITION_NEW_INPUT)
                app = Mock()
                app.input_accepted.wait = AsyncMock()
                app.input_accepted.is_set.return_value = True
                methods = []
                temp = TemporaryDirectory()
                self.addCleanup(temp.cleanup)
                path = _standalone(temp.name)
                policy = {"type": "workspaceWrite", "networkAccess": False,
                          "writableRoots": [str(path), str(path / ".git")],
                          "excludeTmpdirEnvVar": True, "excludeSlashTmp": True}

                async def call(method, params):
                    methods.append((method, params))
                    if method == "thread/items/list":
                        return {"data": [], "nextCursor": None}
                    if method == "turn/start":
                        return {}
                    returned = {**policy, "writableRoots": [str(path / ".git")]} if implicit_cwd else policy
                    return {"thread": {"id": "fixture", "status": {"type": "idle"}},
                            "sandbox": returned, "cwd": str(path), "approvalPolicy": "never"}

                app.call = AsyncMock(side_effect=call)

                @asynccontextmanager
                async def app_context(*args):
                    yield app

                client = Mock(
                    take_next=AsyncMock(side_effect=[offer, StopAsyncIteration()]),
                    report_observation=AsyncMock(), confirm_delivery=AsyncMock(return_value=True),
                )
                config = Configuration(path, path, path, path, path, "127.0.0.1:1", "fixture",
                                       "fixture" if resuming else None, opt_in)
                with patch.object(codex_runtime, "app_server", app_context), patch("builtins.print"):
                    with self.assertRaises(StopAsyncIteration):
                        await codex_runtime._serve(client, "synthetic", config)
                method, thread_args = methods[0]
                self.assertEqual(method, "thread/resume" if resuming else "thread/start")
                self.assertEqual(thread_args["sandbox"], "workspace-write" if opt_in else "read-only")
                self.assertEqual(thread_args["approvalPolicy"], "never")
                if resuming:
                    self.assertEqual(thread_args["threadId"], "fixture")
                    self.assertIs(thread_args["excludeTurns"], True)
                self.assertEqual(thread_args["developerInstructions"], codex_runtime._TASK_INSTRUCTIONS
                                 if opt_in else codex_runtime._CONTEXT_INSTRUCTIONS)
                calls = [params for method, params in methods if method == "turn/start"]
                self.assertEqual(len(calls), 1)
                self.assertEqual(calls[0]["approvalPolicy"], "never")
                self.assertEqual(calls[0]["sandboxPolicy"],
                                 policy if opt_in else {"type": "readOnly", "networkAccess": False})
                client.confirm_delivery.assert_awaited_once_with(message.uid, offer.correlation_uid, "synthetic")


    async def test_start_and_resume_policy_mismatch_stop_before_claim(self):
        with TemporaryDirectory() as directory:
            path = _standalone(directory)
            git_dir = str(path / ".git")
            for thread_id, changes, response_changes in (
                (None, {"writableRoots": [str(path)]}, {}),
                ("fixture", {"writableRoots": []}, {}),
                (None, {"writableRoots": [git_dir, git_dir]}, {}),
                (None, {"writableRoots": [git_dir, str(path.parent)]}, {}),
                (None, {"writableRoots": [str(path), git_dir, str(path.parent)]}, {}),
                ("fixture", {"writableRoots": [git_dir]}, {"cwd": str(path.parent)}),
                (None, {"writableRoots": [git_dir]}, {"approvalPolicy": "on-request"}),
                ("fixture", {"writableRoots": [git_dir], "type": "readOnly"}, {}),
                ("fixture", {"writableRoots": [git_dir], "networkAccess": True}, {}),
                ("fixture", {"writableRoots": [git_dir], "excludeSlashTmp": False}, {}),
                (None, {"writableRoots": [git_dir], "excludeTmpdirEnvVar": False}, {}),
            ):
                with self.subTest(thread_id=thread_id, changes=changes, response_changes=response_changes):
                    config = Configuration(path, path, path, path, path, "127.0.0.1:1", "fixture", thread_id, True)
                    policy = codex_runtime._workspace_write_policy(path)
                    app = Mock(call=AsyncMock(return_value={
                        "thread": {"id": "fixture"}, "cwd": str(path), "approvalPolicy": "never",
                        "sandbox": {**policy, **changes}, **response_changes,
                    }))
                    client = Mock(take_next=AsyncMock())
                    @asynccontextmanager
                    async def app_context(*args):
                        yield app

                    with patch.object(codex_runtime, "app_server", app_context):
                        with self.assertRaisesRegex(AppServerUnavailable, "policy could not be verified"):
                            await codex_runtime._serve(client, "synthetic", config)
                    client.take_next.assert_not_awaited()
                    self.assertEqual(app.call.await_count, 1)


class RetriedHostEvidenceTests(unittest.IsolatedAsyncioTestCase):
    """Exercise the bounded host lookup before any new outward submission."""

    def setUp(self):
        self.first = wire.DeliveryOffer(message=wire.Message(uid=str(uuid4()), content="fixture"),
                                        correlation_uid=str(uuid4()), offer_count=1,
                                        disposition=wire.DELIVERY_DISPOSITION_NEW_INPUT)
        self.retry = wire.DeliveryOffer(message=self.first.message,
                                        correlation_uid=self.first.correlation_uid, offer_count=2)
        self.exact = _text(self.first)
        self.item = self.user_item(self.exact)
        self.ordinary = self.user_item("ordinary user text")

    @staticmethod
    def user_item(text):
        return {"turnId": "fixture-turn", "item": {
            "type": "userMessage", "content": [{"type": "text", "text": text, "text_elements": []}],
        }}

    def host(self, pages, thread="same-thread"):
        """Reject every unexpected route, including a full-history request."""
        app = Mock()
        app.input_accepted.wait = AsyncMock()
        app.input_accepted.is_set.return_value = True
        app.calls = []

        async def call(method, params):
            app.calls.append((method, params))
            if method == "thread/read":
                self.assertEqual(params, {"threadId": "same-thread", "includeTurns": False})
                return {"thread": {"id": thread, "status": {"type": "idle"}}}
            if method == "thread/items/list":
                self.assertEqual({k: v for k, v in params.items() if k != "cursor"},
                                 {"threadId": "same-thread", "limit": 16, "sortDirection": "desc"})
                page = pages[params.get("cursor")]
                if asyncio.isfuture(page):
                    return await page
                if isinstance(page, Exception):
                    raise page
                return page
            self.assertEqual(method, "turn/start")
            self.assertEqual(params["clientUserMessageId"], self.first.message.uid)
            self.assertEqual(params["input"], [{"type": "text", "text": self.exact}])
            return {}

        app.call = AsyncMock(side_effect=call)
        return app

    async def deliver(self, app, offer=None):
        return await _deliver(app, "same-thread", Path("unused"),
                              self.retry if offer is None else offer, fresh=False)

    async def test_older_exact_reoffer_completes_capped_window_without_a_turn(self):
        self.assertEqual(self.exact, _text(self.retry))
        self.assertNotIn("offer_count", self.exact)
        pages = {None: {"data": [self.ordinary] * 16, "nextCursor": "p2"},
                 "p2": {"data": [self.ordinary] * 16, "nextCursor": "p3"},
                 "p3": {"data": [self.ordinary] * 15 + [self.item], "nextCursor": "p4"},
                 "p4": {"data": [self.ordinary] * 16, "nextCursor": "p5"},
                 "p5": {"data": [self.ordinary] * 16}}
        app = self.host(pages)
        self.assertTrue(await self.deliver(app))
        self.assertEqual([p.get("cursor") for m, p in app.calls if m == "thread/items/list"],
                         [None, "p2", "p3", "p4"])
        app.watch_input.assert_not_called()

    async def test_late_conflict_overrides_earlier_exact_match(self):
        changed = self.user_item(self.exact.replace("fixture", "changed"))
        app = self.host({None: {"data": [self.item], "nextCursor": "p2"},
                         "p2": {"data": [changed]}})
        with self.assertRaises(AppServerUnavailable):
            await self.deliver(app)
        app.watch_input.assert_not_called()

    async def test_outside_window_or_absent_reoffer_never_starts_a_turn(self):
        outside = {None: {"data": [self.ordinary], "nextCursor": "2"},
                   **{str(i): {"data": [self.ordinary], "nextCursor": str(i + 1)} for i in range(2, 5)},
                   "5": {"data": [self.item]}}
        for pages in ({None: {"data": []}}, outside):
            with self.subTest(pages=len(pages)):
                app = self.host(pages)
                self.assertFalse(await self.deliver(app))
                app.watch_input.assert_not_called()

    async def test_clean_resume_miss_allows_authorized_retry_exactly_once(self):
        self.first.offer_count = 2
        app = self.host({None: {"data": [self.ordinary], "nextCursor": "2"},
                         **{str(i): {"data": [self.ordinary], "nextCursor": str(i + 1)} for i in range(2, 5)}})
        self.assertTrue(await self.deliver(app, self.first))
        self.assertEqual([m for m, _ in app.calls], ["thread/read"] + ["thread/items/list"] * 4 + ["turn/start"])
        app.watch_input.assert_called_once_with("same-thread", self.exact)

    async def test_wrong_context_or_unfinished_lookup_never_allows_first_offer(self):
        wrong = self.host({}, thread="wrong-thread")
        with self.assertRaises(AppServerUnavailable):
            await self.deliver(wrong, self.first)
        wrong.call.assert_awaited_once()
        for page in (
            {"data": [self.item], "nextCursor": "again"},
            {"data": [self.item] * 17}, {"data": [{}]}, {"data": [self.user_item("LIGHTHOUSE_INPUT malformed")]},
            {"data": [self.item], "nextCursor": {}},
        ):
            with self.subTest(page=tuple(page)):
                app = self.host({None: {"data": [self.item], "nextCursor": "again"}, "again": page})
                with self.assertRaises(AppServerUnavailable):
                    await self.deliver(app, self.first)
                app.watch_input.assert_not_called()

    async def test_one_deadline_covers_metadata_and_unfinished_page(self):
        unfinished = asyncio.get_running_loop().create_future()
        app = self.host({None: unfinished})
        with patch.object(codex_runtime, "_HISTORY_TIMEOUT", 0.03):
            with self.assertRaisesRegex(AppServerUnavailable, "lookup timed out"):
                await self.deliver(app, self.first)
        self.assertEqual([m for m, _ in app.calls], ["thread/read", "thread/items/list"])
        self.assertTrue(unfinished.cancelled())
        app.watch_input.assert_not_called()

    async def test_uncertain_turn_start_checks_evidence_with_no_full_history_fallback(self):
        app = self.host({None: {"data": [self.item]}})
        normal_call = app.call

        async def call(method, params):
            response = await normal_call(method, params)
            if method == "turn/start":
                app.input_accepted.is_set.return_value = False
                raise AppServerUnavailable("synthetic submission response lost")
            return response

        app.call = AsyncMock(side_effect=call)
        self.assertTrue(await _deliver(app, "same-thread", Path("unused"), self.first, fresh=True))
        self.assertEqual([m for m, _ in app.calls],
                         ["thread/read", "turn/start", "thread/read", "thread/items/list"])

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
            return wire.DeliveryOffer(message=message, correlation_uid=str(uuid4()), offer_count=1,
                                        disposition=wire.DELIVERY_DISPOSITION_NEW_INPUT)

        initial, later = make_offer(), make_offer()
        reoffer = wire.DeliveryOffer(message=initial.message, correlation_uid=initial.correlation_uid, offer_count=2)
        submissions = []
        app = Mock()
        app.input_accepted.is_set.return_value = True
        app.input_accepted.wait = AsyncMock()
        thread = {"id": "same-thread", "status": {"type": "idle"}}

        async def host_call(method, args):
            if method == "turn/start":
                submissions.append(args["clientUserMessageId"])
                return {}
            if method == "thread/items/list":
                return {"data": [], "nextCursor": None}
            if method == "thread/read":
                self.assertFalse(args["includeTurns"])
            return {"thread": thread}

        app.call = AsyncMock(side_effect=host_call)

        @asynccontextmanager
        async def host(*args):
            yield app

        denied = grpc.aio.AioRpcError(grpc.StatusCode.PERMISSION_DENIED, (), ())
        channel = Mock()
        client = RuntimeNodeClient(channel)
        rolled_back = grpc.aio.AioRpcError(grpc.StatusCode.UNAVAILABLE, (), (("lighthouse-claim-rolled-back", "true"),))
        claim = client._messages.TakeNext = AsyncMock(side_effect=[
            rolled_back, *(messages.TakeNextResponse(offer=offer) for offer in (initial, reoffer, later)),
            StopAsyncIteration(),
        ])
        real_call = client.call
        client.report_observation = AsyncMock()
        reports = []

        async def rpc(method, request, token):
            if method == "TakeNext":
                return await real_call(method, request, token)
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
        self.assertEqual(claim.await_count, 5)
        self.assertEqual(claim.await_args_list[0].kwargs["metadata"], claim.await_args_list[1].kwargs["metadata"])
        self.assertEqual([(item.message_uid, item.correlation_uid, item.offer_count, item.outcome) for item in reports],
                         [(initial.message.uid, initial.correlation_uid, 2, wire.HANDOFF_OUTCOME_UNCERTAIN)])



class StdioCatalogTests(unittest.IsolatedAsyncioTestCase):
    """Discover the actual official SDK 2.3 child catalog without data or model I/O."""

    async def test_bridge_rejects_legacy_only_authority(self):
        from src.backend.domain.errors import messages as error_messages
        from src.backend.infrastructure.adapters.codex_stdio_bridge import _run

        with patch.dict(os.environ, {"LIGHTHOUSE_CODEX_RUNTIME_SESSION": "synthetic-old"}, clear=True):
            with self.assertRaises(ValueError) as failure:
                await _run("127.0.0.1:1", "unused")
        self.assertEqual(str(failure.exception), error_messages.SESSION_REQUIRED)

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
