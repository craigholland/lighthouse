"""Use a synthetic local Unix WebSocket peer to verify the pinned Windows observer."""

import asyncio
import os
from pathlib import Path
import subprocess
from uuid import uuid4

from src.backend.domain.errors.runtime_client import RuntimeClientProtocolError
from src.backend.infrastructure.adapters.windows.metadata_observer import WindowsCodexMetadataObserver
from tests.test_windows_runtime_journal import NativeWindowsFixture

_FIXTURE = r"""
$ErrorActionPreference = 'Stop'
Add-Type -Path $env:LIGHTHOUSE_OBSERVER_FIXTURE
[LighthouseObserverFixture]::Serve($env:LIGHTHOUSE_OBSERVER_SOCKET, $env:LIGHTHOUSE_OBSERVER_CONTEXT,
                                   $env:LIGHTHOUSE_OBSERVER_AGENT,
                                   $(if($env:LIGHTHOUSE_OBSERVER_MODE){$env:LIGHTHOUSE_OBSERVER_MODE}else{'approval'}))
"""


class WindowsMetadataObserverTests(NativeWindowsFixture):
    """Do not invoke Codex: the temporary peer permits only read-only metadata methods."""

    async def test_malformed_foreign_and_unsupported_contexts_never_select_a_fallback(self):
        """Exercise the actual pinned observer against explicit synthetic wire failures."""
        from src.backend.domain.errors.runtime_client import RuntimeTransportUnconfirmedError

        for number, mode in enumerate(("wrong-version", "eof", "malformed", "wrong-context",
                                       "unknown-state", "duplicate-flag", "foreign-notification")):
            with self.subTest(mode=mode):
                endpoint = self.root / f"owned-{number}.sock"
                context = uuid4()  # Every peer independently checks this exact selector.
                tag = "codex/0.171.0-alpha.13.2 (synthetic)"
                peer = await asyncio.create_subprocess_exec(
                    str(self.executable), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", _FIXTURE,
                    env=os.environ | {"LIGHTHOUSE_OBSERVER_FIXTURE":str(Path(__file__).parent/"runtime_wire/ObserverFixture.cs"),
                                      "LIGHTHOUSE_OBSERVER_SOCKET":str(endpoint), "LIGHTHOUSE_OBSERVER_CONTEXT":str(context),
                                      "LIGHTHOUSE_OBSERVER_AGENT":tag, "LIGHTHOUSE_OBSERVER_MODE":mode},
                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                observer = WindowsCodexMetadataObserver(self.executable, endpoint, context,
                    schema_digest="6207620bfd8e98a03a36330ed5e416b551086b91202f93a3759a937065bf2ca7",
                    expected_user_agent=tag)
                try:
                    self.assertEqual((await asyncio.wait_for(peer.stdout.readline(), 10)).strip(), b"ready")
                    if mode == "foreign-notification":
                        _, facts = await observer.read(deadline=self.deadline(8))
                        self.assertEqual((facts.availability.value, facts.operation.value), ("available", "awaiting_input"))
                    else:
                        with self.assertRaises((RuntimeClientProtocolError, RuntimeTransportUnconfirmedError)):
                            await observer.read(deadline=self.deadline(8))
                finally:
                    await observer.close(deadline=self.deadline(3))
                    try:
                        await asyncio.wait_for(peer.wait(), 3)
                    except TimeoutError:
                        peer.kill()
                        await asyncio.wait_for(peer.wait(), 3)
                self.assertEqual(peer.returncode, 0)

    async def test_owned_metadata_socket_never_answers_approval(self):
        endpoint = self.root / "owned.sock"
        context = uuid4()
        tag = "codex/0.171.0-alpha.13.2 (synthetic)"
        environment = os.environ | dict(
            LIGHTHOUSE_OBSERVER_FIXTURE=str(Path(__file__).resolve().parent/"runtime_wire"/"ObserverFixture.cs"),
            LIGHTHOUSE_OBSERVER_SOCKET=str(endpoint), LIGHTHOUSE_OBSERVER_CONTEXT=str(context), LIGHTHOUSE_OBSERVER_AGENT=tag,
        )
        peer = await asyncio.create_subprocess_exec(str(self.executable), "-NoLogo", "-NoProfile", "-NonInteractive",
            "-Command", _FIXTURE, env=environment, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            ready = await asyncio.wait_for(peer.stdout.readline(), 10)
            if ready.strip() != b"ready":
                raise AssertionError((await peer.stderr.read()).decode(errors="replace"))
            observer = WindowsCodexMetadataObserver(
                self.executable, endpoint, context,
                schema_digest="6207620bfd8e98a03a36330ed5e416b551086b91202f93a3759a937065bf2ca7",
                expected_user_agent=tag,
            )
            try:
                generation, first = await observer.read(deadline=self.deadline(8))
                self.assertEqual((first.availability.value,first.operation.value,first.diagnostic),
                                 ("available","awaiting_input","waiting_on_approval"))
                self.assertEqual(generation.version, 4)
                with self.assertRaises(RuntimeClientProtocolError):
                    await observer.read(deadline=self.deadline(8))
            finally:
                await observer.close(deadline=self.deadline(3))
            self.assertEqual((await asyncio.wait_for(peer.stdout.readline(),5)).strip(), b"closed-without-answer")
            self.assertEqual(await asyncio.wait_for(peer.wait(),3), 0)
        finally:
            if peer.returncode is None:
                peer.kill()
                await peer.wait()
