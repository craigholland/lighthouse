"""Supervise one fixed-purpose native Windows helper over bounded anonymous pipes."""

import asyncio
from collections.abc import Mapping
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from typing import Any

from src.backend.domain.errors.runtime_client import RuntimeJournalHeldError, RuntimeTransportUnconfirmedError

_FRAME_LIMIT = 144 * 1024
_CLOSE_SECONDS = 5
_SOURCE_DIGESTS = {
    "runtime-helper.ps1": "79acc794738aeb7d83ad03fba9a374361f7dfb6ede6f90ad947d5d9b1340333d",
    "RuntimeHelper.cs": "b41894c831ccbb9f7eced0b16e14f6957e3b885c1fb372b610cd09ca0a48b85c",
    "RuntimeObserver.cs": "09c5b9b6ddab5bfd072b7c0b306e19e5c5f1eff59bba2d786524d7bc496a0f76",
    "RuntimeJournal.cs": "efb229986533a2eda21752798b195915c4b3ae8d8046d84d7de4f88945f88bd3",
}
_ENVIRONMENT = frozenset({
    "SYSTEMROOT", "WINDIR", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
    "TEMP", "TMP", "HOMEDRIVE", "HOMEPATH", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA",
})


def _fields(entries: list[tuple[str, Any]]) -> dict[str, Any]:
    """Reject duplicates even in error/handshake frames."""
    unique: dict[str, Any] = {}
    for key, value in entries:
        if key in unique:
            raise ValueError("Duplicate helper field")
        unique[key] = value
    return unique


class WindowsRuntimeHelper:
    """Own only the launched helper process and never reconnect on ambiguity."""

    def __init__(self, process: asyncio.subprocess.Process, *, journal: bool) -> None:
        """Keep the exact inherited pipes and failure classification for this child."""
        self._process = process
        self._journal = journal
        self._lock = asyncio.Lock()
        self._closed = False

    @classmethod
    async def open(
        cls, powershell: Path, configuration: Mapping[str, object], *, deadline: float,
    ) -> WindowsRuntimeHelper:
        """Validate packaged source and exactly one fixed-purpose handshake.

        Argument values never appear in the process command line, environment,
        error output, or a saved bootstrap file. There is no alternate shell.
        """
        journal = configuration.get("channel") == "journal"
        error = RuntimeJournalHeldError if journal else RuntimeTransportUnconfirmedError
        helper = None
        try:
            if (os.name != "nt" or not powershell.is_absolute() or powershell.name.lower() != "pwsh.exe"
                    or not powershell.is_file()):
                raise ValueError("Missing pinned PowerShell executable")
            directory = Path(__file__).resolve().parent
            for name, digest in _SOURCE_DIGESTS.items():
                path = directory / name
                if path.is_symlink() or sha256(path.read_bytes()).hexdigest() != digest:
                    raise ValueError("Native helper source is not pinned")
            async with asyncio.timeout_at(deadline):
                process = await asyncio.create_subprocess_exec(
                    str(powershell), "-NoLogo", "-NoProfile", "-NonInteractive",
                    "-File", str(directory / "runtime-helper.ps1"),
                    stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL, limit=_FRAME_LIMIT,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    env={key: value for key, value in os.environ.items() if key.upper() in _ENVIRONMENT},
                )
                helper = cls(process, journal=journal)
                response = await helper.exchange({**configuration, "version": 1}, deadline=deadline)
                if (set(response) != {"version", "ready"} or type(response["version"]) is not int
                        or response["version"] != 1 or response["ready"] is not True):
                    raise ValueError("Unexpected native helper profile")
                return helper
        except asyncio.CancelledError:
            if helper is not None:
                await helper._abort()
            raise
        except (ValueError, OSError, TimeoutError, RuntimeJournalHeldError, RuntimeTransportUnconfirmedError):
            if helper is not None:
                await helper._abort()
            raise error("Native Runtime helper unavailable") from None

    async def exchange(self, command: Mapping[str, object], *, deadline: float) -> dict[str, Any]:
        """Execute one bounded typed command, retiring the child if framing becomes uncertain."""
        error = RuntimeJournalHeldError if self._journal else RuntimeTransportUnconfirmedError
        started = False
        try:
            async with asyncio.timeout_at(deadline):
                async with self._lock:
                    if self._closed or self._process.returncode is not None:
                        raise ValueError("Native Runtime helper is closed")
                    request = json.dumps(command, ensure_ascii=True, separators=(",", ":"),
                                         allow_nan=False).encode("ascii") + b"\n"
                    if len(request) > _FRAME_LIMIT:
                        raise ValueError("Native Runtime helper request is too large")
                    stdin, stdout = self._process.stdin, self._process.stdout
                    if stdin is None or stdout is None:
                        raise ValueError("Native Runtime helper pipes missing")
                    started = True
                    stdin.write(request)
                    await stdin.drain()
                    response = await stdout.readuntil(b"\n")
                    if len(response) > _FRAME_LIMIT:
                        raise ValueError("Native Runtime helper response is too large")
                    parsed = json.loads(response, object_pairs_hook=_fields)
                    if not isinstance(parsed, dict) or "error" in parsed:
                        raise ValueError("Native Runtime helper held the request")
                    return parsed
        except asyncio.CancelledError:
            if started:
                await self._abort()
            raise
        except (ValueError, TypeError, OSError, TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            if started:
                await self._abort()
            raise error("Native Runtime outcome unconfirmed") from None

    async def close(self, *, deadline: float) -> None:
        """End only this child, requiring confirmed exit by the cleanup deadline."""
        self._closed = True
        if self._process.stdin is not None:
            self._process.stdin.close()
        try:
            async with asyncio.timeout_at(deadline):
                await self._process.wait()
        except TimeoutError:
            await self._abort()
            raise RuntimeTransportUnconfirmedError("Native helper shutdown deadline exceeded") from None

    async def _abort(self) -> None:
        """Stop the owned child after cancellation/ambiguity and never kill another process."""
        self._closed = True
        if self._process.stdin is not None:
            self._process.stdin.close()
        if self._process.returncode is None:
            try:
                self._process.kill()
            except ProcessLookupError:
                pass
        try:
            async with asyncio.timeout(_CLOSE_SECONDS):
                await self._process.wait()
        except TimeoutError:
            raise RuntimeTransportUnconfirmedError("Native helper exit unconfirmed") from None
