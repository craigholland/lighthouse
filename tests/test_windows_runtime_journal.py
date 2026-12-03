"""Exercise the real Windows DPAPI child over private pipes with test-owned bytes."""

import asyncio
import ctypes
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

    async def test_crash_after_flushed_stage_preserves_last_promoted_revision(self) -> None:
        """Interrupt the real journal algorithm immediately before atomic promotion.

        Only a disposable child compiles the source with one fault point after
        its durable stage flush. The restarted reader is the unchanged pinned
        production helper, not the instrumented copy.
        """
        journal = await self.open_channel(self.entropy)
        original = b'{"version":1,"revision":1,"fixture":"last-promoted"}'
        await journal.replace_bytes(original, expected=None, deadline=self.deadline())
        await journal.close(deadline=self.deadline(5))
        ciphertext = (self.root / "runtime-journal.dpapi").read_bytes()
        source = Path(__file__).resolve().parents[1] / "src/backend/infrastructure/adapters/windows/RuntimeJournal.cs"
        script = r"""
$ErrorActionPreference='Stop'
$source=[IO.File]::ReadAllText($env:LIGHTHOUSE_JOURNAL_SOURCE)
$point='stream.Flush(flushToDisk: true);'
if(($source.Split($point).Count-1) -ne 1) { throw 'Fault point is not unique' }
$fault=$point+' Console.WriteLine("stage-flushed"); Console.Out.Flush(); System.Threading.Thread.Sleep(System.Threading.Timeout.Infinite);'
$references=@('System.Runtime','System.Runtime.InteropServices','System.IO.FileSystem',
 'System.IO.FileSystem.DriveInfo','System.IO.FileSystem.AccessControl','System.Security.AccessControl',
 'System.Security.Principal.Windows','System.Security.Claims','System.Security.Cryptography',
 'System.Security.Cryptography.ProtectedData','System.Text.Json','System.Memory','System.Console',
 'System.Threading','System.Threading.Thread','System.Collections','System.Collections.NonGeneric')
Add-Type -TypeDefinition $source.Replace($point,$fault) -ReferencedAssemblies $references
$journal=[LighthouseRuntimeJournal]::new($env:LIGHTHOUSE_FIXTURE_DIRECTORY,[Convert]::FromBase64String($env:LIGHTHOUSE_JOURNAL_ENTROPY))
$journal.Replace([Text.Encoding]::UTF8.GetBytes('{"version":1,"revision":2,"fixture":"never-promoted"}'),1)
"""
        import base64

        child = await asyncio.create_subprocess_exec(
            str(self.executable), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script,
            env=os.environ | {"LIGHTHOUSE_JOURNAL_SOURCE":str(source),
                              "LIGHTHOUSE_FIXTURE_DIRECTORY":str(self.root),
                              "LIGHTHOUSE_JOURNAL_ENTROPY":base64.b64encode(self.entropy).decode()},
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        try:
            ready = await asyncio.wait_for(child.stdout.readline(), 10)
            if ready.strip() != b"stage-flushed":
                detail = await asyncio.wait_for(child.stderr.read(4096), 2)
                self.fail("Synthetic crash child failed before injection: " + detail.decode(errors="replace"))
            stages = list(self.root.glob(".stage-*"))
            self.assertEqual(len(stages), 1)
            self.assertEqual((self.root / "runtime-journal.dpapi").read_bytes(), ciphertext)
        finally:
            if child.returncode is None:
                child.kill()
            await asyncio.wait_for(child.wait(), 5)
        self.assertIsNotNone(child.returncode)
        reopened = await self.open_channel(self.entropy)
        self.assertEqual(await reopened.load_bytes(deadline=self.deadline()), original)
        self.assertEqual(len(list(self.root.glob(".stage-*"))), 1)
        replacement = b'{"version":1,"revision":2,"fixture":"explicit-new-replacement"}'
        await reopened.replace_bytes(replacement, expected=1, deadline=self.deadline())
        self.assertEqual(await reopened.load_bytes(deadline=self.deadline()), replacement)
        await reopened.close(deadline=self.deadline(5))

    async def test_stalled_owned_helper_is_killed_without_stopping_independent_witness(self) -> None:
        """Suspend only an already-owned disposable helper, then exercise its deadline."""
        from time import monotonic

        witness = await asyncio.create_subprocess_exec(
            str(self.executable), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command",
            "[Console]::WriteLine('witness-ready'); [Console]::Out.Flush(); [Console]::ReadLine() | Out-Null",
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        try:
            self.assertEqual((await asyncio.wait_for(witness.stdout.readline(), 10)).strip(), b"witness-ready")
            journal = await self.open_channel(self.entropy)
            process = journal._helper._process
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.OpenProcess.argtypes = (ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32)
            kernel.OpenProcess.restype = ctypes.c_void_p
            kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
            suspend = ctypes.WinDLL("ntdll").NtSuspendProcess
            suspend.argtypes = (ctypes.c_void_p,)
            suspend.restype = ctypes.c_long
            handle = kernel.OpenProcess(0x0800, False, process.pid)
            self.assertTrue(handle)
            try:
                self.assertEqual(suspend(handle), 0)
            finally:
                kernel.CloseHandle(handle)
            started = monotonic()
            with self.assertRaises(RuntimeJournalHeldError):
                await journal.load_bytes(deadline=self.deadline(.25))
            self.assertLess(monotonic()-started, 5.5)
            self.assertIsNotNone(process.returncode)
            self.assertIsNone(witness.returncode)
            reopened = await self.open_channel(self.entropy)
            self.assertIsNone(await reopened.load_bytes(deadline=self.deadline()))
            await reopened.close(deadline=self.deadline(5))
        finally:
            if witness.stdin is not None:
                witness.stdin.close()
            try:
                await asyncio.wait_for(witness.wait(), 3)
            except TimeoutError:
                witness.kill()
                await asyncio.wait_for(witness.wait(), 3)
