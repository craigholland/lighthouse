"""Exercise the real Windows DPAPI child over private pipes with test-owned bytes."""

import asyncio
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from src.backend.domain.errors.runtime_client import RuntimeJournalHeldError
from src.backend.infrastructure.adapters.windows.custody import WindowsJournalChannel

_LOCK_DOWN = r"""
$ErrorActionPreference='Stop'
$directory=[IO.DirectoryInfo]::new($env:LIGHTHOUSE_FIXTURE_DIRECTORY)
$owner=[Security.Principal.WindowsIdentity]::GetCurrent().User
$acl=[Security.AccessControl.DirectorySecurity]::new()
$acl.SetOwner($owner)
$acl.SetAccessRuleProtection($true,$false)
$acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
    $owner,[Security.AccessControl.FileSystemRights]::FullControl,
    [Security.AccessControl.InheritanceFlags]'ContainerInherit,ObjectInherit',
    [Security.AccessControl.PropagationFlags]::None,[Security.AccessControl.AccessControlType]::Allow))
[IO.FileSystemAclExtensions]::SetAccessControl($directory,$acl)
"""


@unittest.skipUnless(os.name == "nt" and os.getenv("LIGHTHOUSE_TEST_NATIVE_HELPER") == "1",
                     "requires explicit disposable Windows helper fixture")
class NativeWindowsFixture(unittest.IsolatedAsyncioTestCase):
    """Exercise exact-byte custody, interprocess lock, rejection and verified cleanup."""

    def setUp(self) -> None:
        executable = shutil.which("pwsh")
        if executable is None:
            raise RuntimeError("Pinned PowerShell unavailable for selected fixture")
        self.executable = Path(executable).resolve()
        directory = TemporaryDirectory(prefix="lighthouse-dot75-pipe-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        env = os.environ | {"LIGHTHOUSE_FIXTURE_DIRECTORY": str(self.root)}
        self.entropy = sha256(b"synthetic public binding A").digest()
        subprocess.run([self.executable, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", _LOCK_DOWN],
                       env=env, capture_output=True, check=True, timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)

    @staticmethod
    def deadline(seconds: float = 10) -> float:
        """Use a fresh bounded fixture deadline, not the client wall clock."""
        return asyncio.get_running_loop().time() + seconds

    async def open_channel(self, entropy: bytes) -> WindowsJournalChannel:
        """Open only the generated disposable directory through the real pinned child."""
        channel = await WindowsJournalChannel.open(
            self.executable, root=self.root, entropy=entropy, deadline=self.deadline(),
        )
        async def close() -> None:
            """Verify that this independently started helper has exited."""
            await channel.close(deadline=self.deadline(5))

        self.addAsyncCleanup(close)
        return channel



class WindowsRuntimeJournalTests(NativeWindowsFixture):
    """Check exact native journal ownership and restart."""

    async def test_native_restart_and_competing_process(self) -> None:
        journal = await self.open_channel(self.entropy)
        self.assertIsNone(await journal.load_bytes(deadline=self.deadline()))
        original = b'{"version":1,"revision":1,"fixture":"only-synthetic"}'
        await journal.replace_bytes(original, expected=None, deadline=self.deadline())
        with self.assertRaises(RuntimeJournalHeldError):
            await self.open_channel(self.entropy)
        revised = b'{"version":1,"revision":2,"fixture":"still-synthetic"}'
        await journal.replace_bytes(revised, expected=1, deadline=self.deadline())
        self.assertEqual(await journal.load_bytes(deadline=self.deadline()), revised)
        await journal.close(deadline=self.deadline(5))

        ciphertext = self.root / "runtime-journal.dpapi"
        self.assertNotIn(b"still-synthetic", ciphertext.read_bytes())
        self.assertFalse(list(self.root.glob(".stage-*")))
        wrong = await self.open_channel(sha256(b"synthetic public binding B").digest())
        with self.assertRaises(RuntimeJournalHeldError):
            await wrong.load_bytes(deadline=self.deadline())
        await wrong.close(deadline=self.deadline(5))

        reopened = await self.open_channel(self.entropy)
        self.assertEqual(json.loads((await reopened.load_bytes(deadline=self.deadline())).decode())["revision"], 2)
        await reopened.close(deadline=self.deadline(5))
