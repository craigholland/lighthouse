"""Private, opt-in Claude work-tool scoping for a trusted local checkout."""

from dataclasses import dataclass, field
import json
from pathlib import Path

from mcp.server.lowlevel import Server
from mcp.types import CallToolRequestParams, CallToolResult, ListToolsResult, PaginatedRequestParams, TextContent, Tool

from src.backend.domain.errors import messages as errors
from src.backend.infrastructure.adapters.workspace_check import WorkConfiguration, run_workspace_check


_NATIVE_TOOLS = ("Read", "Edit")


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

    async def check(self, arguments) -> dict:
        """Accept only the fixed no-argument operation during an owned turn."""
        if arguments not in ({}, None) or not self.turn_open or self.check_active or self.check_unsettled:
            return {"error": errors.WORK_CHECK_UNAVAILABLE}
        self.check_active = True
        try:
            return await run_workspace_check(self.workspace, self.config)
        except TimeoutError:
            return {"error": errors.WORK_CHECK_TIMED_OUT}
        except RuntimeError:
            self.check_unsettled = True
            return {"error": errors.WORK_CHECK_UNSETTLED}
        except (OSError, ValueError):
            return {"error": errors.WORK_CHECK_UNAVAILABLE}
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
                "error": errors.WORK_CHECK_UNAVAILABLE}
            return CallToolResult(content=[TextContent(type="text", text=json.dumps(result))],
                                  isError="error" in result or result.get("exit_code") != 0)
        server.add_request_handler("tools/list", PaginatedRequestParams, list_tools)
        server.add_request_handler("tools/call", CallToolRequestParams, call_tool)
        return server
