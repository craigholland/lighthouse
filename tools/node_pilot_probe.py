"""Run a bounded, short-lived test client inside the disposable Node network."""

import asyncio
from base64 import b64decode, b64encode
from datetime import UTC, datetime
import json
from pathlib import Path
import ssl
import sys
import time

import grpc
import httpx2 as httpx
from lighthouse.node.administration.v1 import administration_pb2 as admin
from lighthouse.node.administration.v1.administration_pb2_grpc import NodeAdministrationServiceStub
from lighthouse.node.runtime.v1 import runtime_pb2 as runtime
from lighthouse.node.runtime.v1.runtime_pb2_grpc import RuntimeParticipationServiceStub
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

CERTIFICATE = "/run/secrets/node_certificate"
BASE = "https://localhost:8001"
SERVICE_TOKEN = "/run/secrets/node_service_token"


def _rpc(request):
    """Invoke the actual TLS endpoint and return only a wire response or status."""
    with grpc.secure_channel("localhost:50052", grpc.ssl_channel_credentials(Path(CERTIFICATE).read_bytes()),
                             options=(("grpc.enable_retries", 0), ("grpc.enable_http_proxy", 0))) as channel:
        service = request["service"]
        method = request["method"]
        if service == "admin":
            stub, wire = NodeAdministrationServiceStub(channel), admin
        else:
            stub, wire = RuntimeParticipationServiceStub(channel), runtime
        message = getattr(wire, method + "Request").FromString(b64decode(request["request"], validate=True))
        metadata = ()
        if request.get("authenticate_backend"):
            metadata = (("authorization", "Bearer " + Path(SERVICE_TOKEN).read_text().strip()),)
        try:
            response = getattr(stub, method)(message, timeout=5, metadata=metadata)
        except grpc.RpcError as error:
            return {"status": error.code().name}
        return {"status": "OK", "response": b64encode(response.SerializeToString()).decode("ascii")}


def _heartbeat_window(request):
    """Measure renewal and expiry in one attached client and one clock domain."""
    sent = time.monotonic()
    first = _rpc(request)
    if first["status"] != "OK":
        return {"before_expiry": first["status"]}
    expiry = runtime.HeartbeatResponse.FromString(b64decode(first["response"], validate=True)).access.expires_datetime
    remaining = (expiry.ToDatetime(tzinfo=UTC) - datetime.now(UTC)).total_seconds()
    if not 58 <= remaining <= 60:
        return {"before_expiry": "UNEXPECTED_TTL", "remaining": remaining}
    time.sleep(remaining + 0.45)
    second = _rpc(request)
    return {
        "before_expiry": "OK", "after_expiry": second["status"],
        "remaining": remaining, "elapsed": time.monotonic() - sent,
        "renewed": expiry.ToDatetime(tzinfo=UTC).isoformat(),
    }


def _http(request):
    """Check the real HTTPS health or missing/dependency-failed SDK authorization."""
    with httpx.Client(verify=ssl.create_default_context(cafile=CERTIFICATE),
                      trust_env=False, timeout=5) as http:
        response = http.request(request["method"], BASE + request["path"],
                                headers=request.get("headers"), content=request.get("content"))
        return {"status": response.status_code, "body": response.text}


async def _mcp(token):
    """Initialize through the official SDK client, with no tools or Agent turn."""
    async with httpx.AsyncClient(verify=ssl.create_default_context(cafile=CERTIFICATE),
                                 trust_env=False, timeout=5, headers={"Authorization": "Bearer " + token}) as http:
        async with streamable_http_client(BASE + "/mcp", http_client=http) as (read, write):
            async with ClientSession(read, write) as session:
                result = await session.initialize()
                return {"name": result.server_info.name}


def main():
    """Accept one synthetic test invocation via stdin, not shell arguments."""
    request = json.load(sys.stdin)
    action = request["action"]
    if action == "rpc":
        result = _rpc(request)
    elif action == "heartbeat_window":
        result = _heartbeat_window(request)
    elif action == "http":
        result = _http(request)
    elif action == "mcp":
        result = asyncio.run(asyncio.wait_for(_mcp(request["token"]), timeout=10))
    else:
        raise ValueError("Unsupported disposable probe")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
