"""Private, opt-in Claude work-tool scoping for a trusted local checkout."""

import asyncio
from contextlib import suppress
from dataclasses import dataclass, field
import json
from math import isfinite
import os
from pathlib import Path
import subprocess

from mcp.server.lowlevel import Server
from mcp.types import CallToolRequestParams, CallToolResult, ListToolsResult, PaginatedRequestParams, TextContent, Tool

from src.backend.domain.errors import messages as errors
from src.backend.infrastructure.adapters.node_proof import read_configuration_file


_NATIVE_TOOLS = ("Read", "Edit")
_OUTPUT_LIMIT = 8192
_CHECK_ENV = ("SYSTEMROOT", "WINDIR", "TEMP", "TMP")


@dataclass(frozen=True, slots=True)
class WorkConfiguration:
    """Store only the fixed operator-supplied check invocation."""

    argv: tuple[str, ...]
    timeout_seconds: float


def read_work_configuration(path: Path, workspace: Path) -> WorkConfiguration:
    """Read a small private operator file outside the writable checkout."""
    try:
        if path.is_relative_to(workspace):
            raise ValueError
        data = json.loads(read_configuration_file(str(path), 8192))
        if not isinstance(data, dict) or set(data) != {"check_argv", "check_timeout_seconds"}:
            raise ValueError
        argv, seconds = data["check_argv"], data["check_timeout_seconds"]
        if (not isinstance(argv, list) or not argv
                or not all(isinstance(arg, str) and "\0" not in arg for arg in argv)
                or type(seconds) not in (int, float) or not isfinite(seconds) or seconds <= 0):
            raise ValueError
        exe = Path(argv[0])
        if (not exe.is_absolute() or not exe.is_file()
                or (os.name == "nt" and exe.suffix.lower() != ".exe")):
            raise ValueError
        return WorkConfiguration(tuple(argv), seconds)
    except (OSError, RuntimeError, ValueError, OverflowError):
        raise ValueError(errors.CLAUDE_WORK_CONFIG_INVALID) from None


async def _check_output(process: asyncio.subprocess.Process) -> str:
    """Drain the pipe without retaining unbounded child output."""
    output = bytearray()
    while chunk := await process.stdout.read(4096):
        output.extend(chunk[:max(0, _OUTPUT_LIMIT - len(output))])
    await process.wait()
    return output.decode("utf-8", "replace")


@dataclass(slots=True)
class ClaudeWork:
    """Keep host permissions and unsettled work local to this SDK client."""

    workspace: Path
    config: WorkConfiguration
    turn_open: bool = False
    native_active: set[str] = field(default_factory=set)
    check_active: bool = False
    check_unsettled: bool = False

    @property
    def quiet(self) -> bool:
        """Distinguish proved local settlement from incomplete hook or Check cleanup."""
        return not (self.native_active or self.check_active or self.check_unsettled)

    async def pre(self, data, tool_uid, _context):
        """Fail closed, including for preapproved native tools."""
        arguments = data.get("tool_input")
        raw = arguments.get("file_path") if isinstance(arguments, dict) else None
        allowed = False
        if (self.turn_open and data.get("tool_name") in _NATIVE_TOOLS
                and isinstance(raw, str) and raw and isinstance(tool_uid, str) and tool_uid):
            try:
                candidate = Path(raw)
                if candidate.is_absolute() and candidate.is_relative_to(self.workspace):
                    candidate = candidate.resolve(strict=True)
                    allowed = candidate.is_relative_to(self.workspace) and candidate.is_file()
            except (OSError, RuntimeError, ValueError):
                pass
        if allowed:
            self.native_active.add(tool_uid)
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                "permissionDecision": "allow" if allowed else "deny",
                "permissionDecisionReason": errors.CLAUDE_WORK_PATH_BOUNDARY}}

    async def post(self, _data, tool_uid, _context):
        """Observe both the positive and failed completion of a native invocation."""
        self.native_active.discard(tool_uid)
        return {}

    async def _run_check(self):
        """Run fixed argv without shell or inherited provider/Node credentials."""
        env = {key: os.environ[key] for key in _CHECK_ENV if key in os.environ}
        process = await asyncio.create_subprocess_exec(
            *self.config.argv, cwd=self.workspace, env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )
        try:
            async with asyncio.timeout(self.config.timeout_seconds):
                output = await _check_output(process)
            return {"exit_code": process.returncode, "output": output}
        finally:
            if process.returncode is None:
                try:
                    with suppress(ProcessLookupError):
                        process.kill()
                    async with asyncio.timeout(3):
                        await _check_output(process)
                except (OSError, TimeoutError):
                    self.check_unsettled = True

    async def check(self, arguments) -> dict:
        """Accept only the fixed no-argument operation during an owned turn."""
        if arguments not in ({}, None) or not self.turn_open or self.check_active or self.check_unsettled:
            return {"error": errors.CLAUDE_CHECK_NOT_AVAILABLE}
        self.check_active = True
        try:
            return await self._run_check()
        except TimeoutError:
            return {"error": errors.CLAUDE_CHECK_TIMED_OUT}
        except (OSError, ValueError):
            return {"error": errors.CLAUDE_CHECK_NOT_AVAILABLE}
        finally:
            self.check_active = False

    def server(self) -> Server:
        """Expose Check on a separate in-process SDK MCP server."""
        server = Server("work")

        async def list_tools(_context, _params):
            """Advertise just the operator's Check with an empty input object."""
            return ListToolsResult(tools=[Tool(name="check", description="Run the configured workspace check.",
                inputSchema={"type": "object", "properties": {}, "additionalProperties": False})])

        async def call_tool(_context, params):
            """Reject extra arguments at dispatch as well as in the schema."""
            result = await self.check(params.arguments) if params.name == "check" else {
                "error": errors.CLAUDE_CHECK_NOT_AVAILABLE}
            return CallToolResult(content=[TextContent(type="text", text=json.dumps(result))],
                                  isError="error" in result or result.get("exit_code") != 0)
        server.add_request_handler("tools/list", PaginatedRequestParams, list_tools)
        server.add_request_handler("tools/call", CallToolRequestParams, call_tool)
        return server
