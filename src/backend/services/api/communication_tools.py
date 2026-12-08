"""Describe and translate the six approved Runtime MCP operations."""

import json

from google.protobuf.json_format import MessageToDict, ParseDict, ParseError
from lighthouse.node.messaging.v1 import messaging_pb2 as wire
from mcp.types import CallToolRequestParams, CallToolResult, ListToolsResult, PaginatedRequestParams, TextContent, Tool

from src.backend.domain.errors import messages as error_messages
from src.backend.services.models.communications import MAX_REQUEST_BYTES, MAX_RESPONSE_BYTES


_STRING = {"type": "string"}
_ID = {"type": "string", "format": "uuid"}
_PARTICIPANT = {"oneOf": [
    {"type": "object", "properties": {"owner": {"type": "object", "maxProperties": 0}},
     "required": ["owner"], "additionalProperties": False},
    {"type": "object", "properties": {"project_role_uid": _ID},
     "required": ["project_role_uid"], "additionalProperties": False},
]}


def _object(properties: dict, required: list[str]) -> dict:
    """Reject unspecified tool arguments rather than silently dropping them."""
    return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}


_DRAFT = {
    "project_uid": _ID, "recipient": _PARTICIPANT,
    "content": {"type": "string", "minLength": 1, "maxLength": 16_384}, "reply_to_uid": _ID,
}


def _tool(name: str, description: str, schema: dict, method: str, request: type) -> tuple:
    """Bind one official SDK Tool declaration to its consumed native RPC shape."""
    return (Tool(name=name, description=description, inputSchema=schema), method, request)


_TOOLS = {
    "lighthouse_project_context": _tool(
        "lighthouse_project_context", "List the project roles and your own role without exposing other Runtime identities.",
        _object({"project_uid": _ID}, ["project_uid"]), "GetProjectContext", wire.GetProjectContextRequest,
    ),
    "lighthouse_prepare_message": _tool(
        "lighthouse_prepare_message",
        "Build a validated, unpersisted message candidate, not proof of acceptance. "
        "Keep the complete returned value unchanged for submit and exact retry.",
        _object({"draft": _object(_DRAFT, ["project_uid", "recipient", "content"])}, ["draft"]),
        "PrepareMessage", wire.PrepareMessageRequest,
    ),
    "lighthouse_submit_message": _tool(
        "lighthouse_submit_message",
        "Submit one complete valid message; Prepare is a convenience, not a required proof. "
        "Reuse every original field and UID for exact retry; a fresh UID is a distinct send. "
        "An unknown result remains uncertain even if a later retry is denied. Never prepare a replacement to retry.",
        _object({"message": _object({**_DRAFT, "uid": _ID, "sender": _PARTICIPANT, "created_datetime": _STRING},
                                    ["uid", "project_uid", "sender", "recipient", "content", "created_datetime"])},
                ["message"]), "SubmitMessage", wire.SubmitMessageRequest,
    ),
    "lighthouse_acknowledge_read": _tool(
        "lighthouse_acknowledge_read", "Explicitly report that you have read the offered input, using its original correlation.",
        _object({"message_uid": _ID, "correlation_uid": _ID}, ["message_uid", "correlation_uid"]),
        "Acknowledge", wire.AcknowledgeRequest,
    ),
    "lighthouse_sent_status": _tool(
        "lighthouse_sent_status", "Check the status of a message sent by your current role.",
        _object({"message_uid": _ID}, ["message_uid"]), "GetSentStatus", wire.GetSentStatusRequest,
    ),
    "lighthouse_conversation": _tool(
        "lighthouse_conversation", "Read a bounded snapshot of messages involving your current role.",
        _object({"project_uid": _ID, "limit": {"type": "integer", "minimum": 1, "maximum": 100}}, ["project_uid"]),
        "GetConversation", wire.GetConversationRequest,
    ),
}


def install_tools(server, execute) -> None:
    """Register the shared schema and handlers with the official 2.3 SDK."""

    async def list_tools(_context, _params) -> ListToolsResult:
        """Advertise only the six consumed communication operations."""
        return ListToolsResult(tools=[entry[0] for entry in _TOOLS.values()])

    def result(output: dict, *, error: bool = False) -> CallToolResult:
        """Bound the encoded MCP result including its JSON text envelope."""
        response = CallToolResult(
            content=[TextContent(type="text", text=json.dumps(output, ensure_ascii=False))], is_error=error,
        )
        if len(response.model_dump_json().encode()) > MAX_RESPONSE_BYTES - 1024:
            return CallToolResult(content=[TextContent(type="text", text=json.dumps({
                "error": error_messages.HISTORY_RESP_EXCEED_LIMIT,
            }))], is_error=True)
        return response

    async def call_tool(_context, params) -> CallToolResult:
        """Translate bounded tool arguments; never accept or return a bearer."""
        item = _TOOLS.get(params.name)
        arguments = params.arguments or {}
        if item is None or len(json.dumps(arguments).encode()) > MAX_REQUEST_BYTES:
            return result({"error": error_messages.COMM_TOOL_REQ_INVALID}, error=True)
        tool, method, request = item
        if arguments.keys() - tool.input_schema["properties"].keys():
            return result({"error": error_messages.COMM_ARGS_INVALID}, error=True)
        try:
            value = ParseDict(arguments, request())
        except (ParseError, ValueError, TypeError):
            return result({"error": error_messages.COMM_ARGS_INVALID}, error=True)
        if params.name == "lighthouse_acknowledge_read":
            value.milestone = 1
        response = await execute(method, value)
        if isinstance(response, dict):
            return result(response, error=True)
        if response.ByteSize() > MAX_RESPONSE_BYTES:
            return result({"error": error_messages.HISTORY_RESP_EXCEED_LIMIT}, error=True)
        return result(MessageToDict(response, preserving_proto_field_name=True))

    server.add_request_handler("tools/list", PaginatedRequestParams, list_tools)
    server.add_request_handler("tools/call", CallToolRequestParams, call_tool)
