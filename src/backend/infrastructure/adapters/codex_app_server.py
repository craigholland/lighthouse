"""Use only official local Codex App Server stdio for one dedicated context."""

import asyncio
from collections.abc import Mapping
from contextlib import asynccontextmanager
import json
from pathlib import Path


_TIMEOUT = 20
_FRAME_LIMIT = 16 * 1024 * 1024


class AppServerUnavailable(RuntimeError):
    """The host could not establish a supported context or input outcome."""


@asynccontextmanager
async def app_server(executable: Path, cwd: Path, environment: Mapping[str, str], configuration: tuple[str, ...]):
    """Own one local subprocess and bound shutdown without starting a listener."""
    try:
        process = await asyncio.create_subprocess_exec(
            str(executable), "app-server", "--listen", "stdio://", *configuration, cwd=cwd, env=environment,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, limit=_FRAME_LIMIT,
        )
    except OSError:
        raise AppServerUnavailable("Codex App Server could not start") from None
    client = AppServer(process)
    try:
        await client.initialize()
        yield client
    finally:
        process.stdin.close()
        try:
            await asyncio.wait_for(process.wait(), timeout=5)
        except TimeoutError:
            if process.returncode is None:
                process.kill()
            await asyncio.wait_for(process.wait(), timeout=5)
        finally:
            client.reader.cancel()
            await asyncio.gather(client.reader, return_exceptions=True)


class AppServer:
    """Dispatch newline-delimited responses while retaining only bounded input evidence."""

    def __init__(self, process: asyncio.subprocess.Process) -> None:
        """Start a reader that never logs model output or child configuration."""
        self._process = process
        self._next = 0
        self._pending: dict[int, asyncio.Future] = {}
        self._expected: tuple[str, str] | None = None
        self.input_accepted = asyncio.Event()
        self.blocked = False
        self.reader = asyncio.create_task(self._read())

    async def initialize(self) -> None:
        """Complete documented App Server stdio handshake."""
        await self.call("initialize", {"clientInfo": {"name": "lighthouse", "version": "0.1.0"}})
        await self._send({"method": "initialized"})

    async def _send(self, frame: dict) -> None:
        """Write one structured RPC frame without ever printing its payload."""
        data = json.dumps(frame, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"
        if len(data) > _FRAME_LIMIT:
            raise AppServerUnavailable("Codex request exceeds the frame limit")
        try:
            self._process.stdin.write(data)
            await asyncio.wait_for(self._process.stdin.drain(), timeout=_TIMEOUT)
        except (OSError, TimeoutError):
            raise AppServerUnavailable("Codex App Server request outcome is unknown") from None

    async def call(self, method: str, params: dict) -> dict:
        """Call the official method once; timeout is uncertainty, not a retry."""
        if self.reader.done() or self.blocked:
            raise AppServerUnavailable("Codex App Server is unavailable or needs operator attention")
        self._next += 1
        key = self._next
        future = asyncio.get_running_loop().create_future()
        self._pending[key] = future
        try:
            await self._send({"method": method, "id": key, "params": params})
            return await asyncio.wait_for(future, timeout=_TIMEOUT)
        except TimeoutError:
            raise AppServerUnavailable("Codex App Server request outcome is unknown") from None
        finally:
            self._pending.pop(key, None)

    def watch_input(self, thread_uid: str, exact_input: str) -> None:
        """Observe acceptance only for the exact submission in the retained context."""
        self._expected = (thread_uid, exact_input)
        self.input_accepted.clear()

    @staticmethod
    def matches(item: dict, exact_input: str) -> bool:
        """Distinguish a user input item from model/tool output or incidental text."""
        parts = item.get("content", [])
        return (item.get("type") == "userMessage" and isinstance(parts, list) and len(parts) == 1
                and parts[0].get("type") == "text" and parts[0].get("text") == exact_input
                and not parts[0].get("text_elements"))

    async def _read(self) -> None:
        """Match responses, observe input evidence, and never resolve approvals."""
        try:
            while line := await self._process.stdout.readline():
                frame = json.loads(line)
                method, key = frame.get("method"), frame.get("id")
                if isinstance(method, str) and key is not None:
                    self.blocked = True
                    break
                if method in ("item/started", "item/completed") and self._expected is not None:
                    expected_thread, expected_input = self._expected
                    args = frame.get("params", {})
                    if args.get("threadId") == expected_thread and self.matches(args.get("item", {}), expected_input):
                        self.input_accepted.set()
                if key in self._pending:
                    future = self._pending[key]
                    if not future.done():
                        result = frame.get("result")
                        if isinstance(result, dict) and "error" not in frame:
                            future.set_result(result)
                        else:
                            future.set_exception(AppServerUnavailable("Codex App Server rejected the request"))
        except (OSError, ValueError, TypeError, AttributeError):
            self.blocked = True
        finally:
            self.blocked = True
            for future in self._pending.values():
                if not future.done():
                    future.set_exception(AppServerUnavailable("Codex App Server input boundary closed"))
