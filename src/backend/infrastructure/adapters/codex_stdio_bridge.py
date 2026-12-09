"""Serve the approved communications tools over official MCP stdio."""

import argparse
import asyncio
import os

import grpc
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.messaging import SubmissionUncertainError
from src.backend.infrastructure.adapters.node_proof import read_configuration_file
from src.backend.infrastructure.adapters.prepared_messages import PreparedMessages
from src.backend.infrastructure.adapters.runtime_tool_errors import tool_failure
from src.backend.infrastructure.adapters.runtime_node_client import HOST_TOKEN_ENV, RuntimeNodeClient, node_channel
from src.backend.services.api.communication_tools import install_tools


async def _run(target: str, ca_file: str, *, prepared_references: bool = False) -> None:
    """Share the adapter's Session without initiating a second authentication."""
    token = os.environ.get(HOST_TOKEN_ENV, "")
    if not token:
        raise ValueError(error_messages.SESSION_REQUIRED)
    trust = read_configuration_file(ca_file, 65_536)
    async with node_channel(target, trust) as channel:
        runtime = RuntimeNodeClient(channel)

        async def execute(method, request):
            """Use the parent's bearer and map errors without leaking transport details."""
            try:
                return await runtime.call(method, request, token)
            except (grpc.RpcError, SubmissionUncertainError) as error:
                return tool_failure(method, error)

        server = Server("Lighthouse Runtime")
        with PreparedMessages() as prepared:
            install_tools(server, execute, prepared_scope=(lambda: prepared) if prepared_references else None)
            async with stdio_server() as (reader, writer):
                await server.run(reader, writer, server.create_initialization_options())


def main() -> None:
    """Use explicit local Node trust and the inherited integration-only bearer."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True)
    parser.add_argument("--ca-file", required=True)
    parser.add_argument("--prepared-message-references", action="store_true")
    args = parser.parse_args()
    try:
        asyncio.run(_run(args.target, args.ca_file, prepared_references=args.prepared_message_references))
    except (OSError, ValueError, grpc.RpcError):
        raise SystemExit(error_messages.STDIO_AUTHORITY_UNAVAILABLE) from None


if __name__ == "__main__":
    main()
