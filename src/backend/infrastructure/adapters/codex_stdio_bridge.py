"""Serve the approved communications tools over official MCP stdio."""

import argparse
import asyncio
import os

import grpc
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from src.backend.domain.errors import messages as error_messages
from src.backend.infrastructure.adapters.node_proof import read_configuration_file
from src.backend.infrastructure.adapters.runtime_node_client import HOST_TOKEN_ENV, RuntimeNodeClient, node_channel
from src.backend.services.api.communication_tools import install_tools


async def _run(target: str, ca_file: str) -> None:
    """Share the adapter's Session without initiating a second authentication."""
    token = os.environ.get(HOST_TOKEN_ENV, "")
    if not token:
        raise ValueError(error_messages.CURRENT_RUNTIME_SESSION_IS_REQUIRED)
    trust = read_configuration_file(ca_file, 65_536)
    async with node_channel(target, trust) as channel:
        runtime = RuntimeNodeClient(channel)

        async def execute(method, request):
            """Use the parent's bearer and map errors without leaking transport details."""
            try:
                return await runtime.call(method, request, token)
            except grpc.RpcError as error:
                code = error.code()
                if code == grpc.StatusCode.RESOURCE_EXHAUSTED:
                    return {"error": error_messages.HISTORY_EXCEEDS_THE_RESPONSE_LIMIT_REQUEST_FEWER_RECORDS}
                if code == grpc.StatusCode.ALREADY_EXISTS:
                    return {"error": error_messages.MESSAGE_UID_IDENTIFIES_A_DIFFERENT_MESSAGE}
                uncertain = method == "SubmitMessage" and code in (
                    grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED, grpc.StatusCode.CANCELLED,
                    grpc.StatusCode.UNKNOWN,
                )
                return {"error": error_messages.COMMUNICATION_COULD_NOT_BE_CONFIRMED, "outcome_unknown": uncertain}

        server = Server("Lighthouse Runtime")
        install_tools(server, execute)
        async with stdio_server() as (reader, writer):
            await server.run(reader, writer, server.create_initialization_options())


def main() -> None:
    """Use explicit local Node trust and the inherited integration-only bearer."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True)
    parser.add_argument("--ca-file", required=True)
    args = parser.parse_args()
    try:
        asyncio.run(_run(args.target, args.ca_file))
    except (OSError, ValueError, grpc.RpcError):
        raise SystemExit(error_messages.LIGHTHOUSE_STDIO_BRIDGE_COULD_NOT_ESTABLISH_RUNTIME_AUTHORITY) from None


if __name__ == "__main__":
    main()
