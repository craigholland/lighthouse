"""Manually attach one authorized existing Dot chat to a local Lighthouse Node."""

import argparse
import asyncio
import base64
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import hmac
import logging
from pathlib import Path
import sys
import secrets
from uuid import UUID

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key
import grpc
from mcp.server.lowlevel import Server
from mcp.shared.exceptions import MCPError
from mcp.types import RequestParams
from pydantic import ConfigDict
from starlette.responses import JSONResponse
import uvicorn

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.messaging import DeliveryUnavailableError, SubmissionUncertainError
from src.backend.domain.communication import DeliveryDisposition
from src.backend.infrastructure.adapters.dot_context import (
    EVENT_NAME, SUBSCRIPTION_SECONDS, context_reference, delivery_event,
)
from src.backend.infrastructure.adapters.dot_webhook import post_signed
from src.backend.infrastructure.adapters.node_proof import read_configuration_file, read_service_token
from src.backend.infrastructure.adapters.prepared_messages import PreparedMessages
from src.backend.infrastructure.adapters.runtime_tool_errors import tool_failure
from src.backend.infrastructure.adapters.runtime_node_client import RuntimeNodeClient, node_channel
from src.backend.services.api.communication_tools import install_tools
from src.backend.services.api.communication_wire import identity, read_offer


_ROOT = Path(__file__).resolve().parents[4]
_UUID_FIELD = {"type": "string", "format": "uuid"}


@dataclass(frozen=True, slots=True)
class Configuration:
    """Keep the protected operator binding distinct from every credential."""

    target: str
    runtime_uid: str
    context_uid: UUID
    key_file: Path
    ca_file: Path
    transport_token_file: Path
    port: int


@dataclass(frozen=True, slots=True)
class _Subscription:
    """Hold one verified destination and signing secret only for its lifetime."""

    uid: str
    url: str = field(repr=False)
    secret: str = field(repr=False)
    expires: datetime


class _EventParams(RequestParams):
    """Let only the SDK's extension handler surface event-specific parameters."""

    model_config = ConfigDict(extra="allow")


def _denied(reason):
    """Return a fixed error without leaking callback or signing material."""
    return MCPError(-32015, reason)


async def _advertise(ctx, next_call):
    """Declare extension support on the serialized discovery and legacy handshake."""
    result = await next_call(ctx)
    if ctx.method in ("initialize", "server/discover") and isinstance(result, dict):
        result.setdefault("capabilities", {})["events"] = {}
    return result


class DotEvents:
    """Bind one authorized context filter to one verified ephemeral subscription."""

    def __init__(self, context_uid: UUID):
        """Initialize an empty subscription and serialize destination transitions."""
        self.context_uid = context_uid
        self._selected = None
        self._prepared = None
        self._lock = asyncio.Lock()

    def _select(self, subscription):
        """Retire references before changing the exact verified subscription."""
        if self._prepared is not None:
            self._prepared.close()
        self._selected = subscription
        self._prepared = PreparedMessages() if subscription is not None else None

    def prepared_scope(self):
        """Return only the prepared scope of the current unexpired subscription."""
        return self._prepared if self.current() is not None else None

    def current(self):
        """Return only the unexpired exact subscription object."""
        active = self._selected
        if active is not None and datetime.now(UTC) >= active.expires:
            self._select(None)
            return None
        return active

    def _matches(self, params):
        """Match only the configured filter; the filter grants no authority."""
        return params.get("name") == EVENT_NAME and params.get("arguments") == {
            "context_uid": str(self.context_uid),
        }

    async def list_events(self, _ctx, _params):
        """Advertise only the role-safe immutable Message event."""
        return {"events": [{
            "name": EVENT_NAME, "description": "A role-addressed Lighthouse Message is available.",
            "delivery": ["webhook"],
            "inputSchema": {"type": "object", "properties": {"context_uid": _UUID_FIELD},
                            "required": ["context_uid"], "additionalProperties": False},
            "payloadSchema": {"type": "object", "properties": {
                "context_uid": _UUID_FIELD, "message": {"type": "object"}, "correlation_uid": _UUID_FIELD,
            }, "required": ["context_uid", "message", "correlation_uid"], "additionalProperties": False},
        }]}

    async def subscribe(self, _ctx, params):
        """Verify the signed callback challenge before installing one finite subscription."""
        p = params.model_dump(by_alias=True, exclude_none=True)
        delivery = p.get("delivery")
        ttl = p.get("ttlMs", SUBSCRIPTION_SECONDS * 1000)
        if (not self._matches(p) or not isinstance(delivery, dict) or delivery.get("mode") != "webhook"
                or type(ttl) is not int or ttl < 1):
            raise _denied(error_messages.DOT_SUB_UNSUPPORTED)
        url, secret = delivery.get("url"), delivery.get("secret")
        try:
            if not isinstance(url, str) or not isinstance(secret, str) or len(secret) > 94 or not secret.startswith("whsec_"):
                raise ValueError
            if not 24 <= len(base64.b64decode(secret[6:], validate=True)) <= 64:
                raise ValueError
        except ValueError:
            raise _denied(error_messages.DOT_CALLBACK_CRED_INVALID) from None
        async with self._lock:
            active = self.current()
            if active is not None and active.url != url:
                raise _denied(error_messages.DOT_CALLBACK_CONFLICT)
            uid = "sub_" + sha256(f"{context_reference(self.context_uid)}:{url}".encode()).hexdigest()[:24]
            challenge = secrets.token_urlsafe(24)
            expires = datetime.now(UTC) + timedelta(milliseconds=min(ttl, SUBSCRIPTION_SECONDS * 1000))
            try:
                result = await post_signed(url, secret, uid, "verification_" + secrets.token_hex(8),
                                           {"type": "verification", "challenge": challenge},
                                           expires=expires, verification=True)
                echo = result.get("challenge") if isinstance(result, dict) else None
                if not isinstance(echo, str) or not echo.isascii() or not hmac.compare_digest(echo, challenge):
                    raise ValueError
                if datetime.now(UTC) >= expires:
                    raise TimeoutError
            except Exception:
                raise _denied(error_messages.DOT_CHALLENGE_UNVERIFIED) from None
            self._select(_Subscription(uid, url, secret, expires))
            return {"id": uid, "refreshBefore": expires.isoformat(), "cursor": None, "truncated": False}

    async def unsubscribe(self, _ctx, params):
        """Clear only the exact configured event and callback."""
        p = params.model_dump(by_alias=True, exclude_none=True)
        delivery = p.get("delivery")
        if not self._matches(p) or not isinstance(delivery, dict) or delivery.get("mode") != "webhook":
            raise _denied(error_messages.DOT_SUB_UNSUPPORTED)
        async with self._lock:
            active = self.current()
            if active is not None and active.url == delivery.get("url"):
                self._select(None)
        return {}

    async def send_first(self, active, offer):
        """Send authorized new input once, never converting HTTP to a receipt."""
        async with self._lock:
            if self.current() is not active or offer.disposition is not DeliveryDisposition.NEW_INPUT:
                return
            event = delivery_event(offer, self.context_uid)
            try:
                await post_signed(active.url, active.secret, active.uid, event["eventId"], event,
                                  expires=active.expires)
            except Exception:
                # The attempt is already authoritative and uncertain. Do not re-send.
                print(error_messages.DOT_CALLBACK_UNCONFIRMED, flush=True)


class _PrivateAccess:
    """Authenticate the tunnel-injected local transport principal, never the Runtime key."""

    def __init__(self, app, token):
        """Keep the exact local HTTP bearer in the dedicated process."""
        self.app = app
        self._expected = b"Bearer " + token

    async def __call__(self, scope, receive, send):
        """Reject missing, changed or duplicate bearer headers before MCP dispatch."""
        if scope["type"] == "http":
            values = [value for name, value in scope["headers"] if name == b"authorization"]
            if len(values) != 1 or not hmac.compare_digest(values[0], self._expected):
                await JSONResponse({"error": error_messages.DOT_PRIVATE_TRANSPORT_REQUIRED}, status_code=401)(scope, receive, send)
                return
        await self.app(scope, receive, send)


def _app(events, client, token, transport_token):
    """Serve only the six existing tool RPCs and the supported event extension."""
    server = Server("Lighthouse Dot", version="0.1.0")
    server.middleware.append(_advertise)

    async def execute(method, request):
        """Translate through the same current Node Session; hide raw RPC failures."""
        if events.current() is None:
            return {"error": error_messages.DOT_SUB_INACTIVE}
        try:
            return await client.call(method, request, token)
        except (grpc.RpcError, SubmissionUncertainError) as error:
            return tool_failure(method, error)

    install_tools(server, execute, prepared_scope=events.prepared_scope)
    for name, handler in (("events/list", events.list_events), ("events/subscribe", events.subscribe),
                          ("events/unsubscribe", events.unsubscribe)):
        server.add_request_handler(name, _EventParams, handler)
    return _PrivateAccess(server.streamable_http_app(host="127.0.0.1", stateless_http=True, json_response=True),
                          transport_token)


async def _heartbeat(client, token):
    """Renew authority every 15 seconds independently of subscription and callback waits."""
    loop = asyncio.get_running_loop()
    due = loop.time()
    while True:
        due += 15
        await asyncio.sleep(max(0, due - loop.time()))
        await client.heartbeat(token)
        due = max(due, loop.time() - 15)


async def _poll(client, token, events):
    """Leave pending work unclaimed until exact callback readiness is established."""
    while True:
        active = events.current()
        if active is not None:
            try:
                offered = await client.take_next(token, host_context_ref=context_reference(events.context_uid),
                                                 idempotent_acceptance=False)
            except DeliveryUnavailableError:
                print(error_messages.DELIVERY_CLAIM_UNCONFIRMED, file=sys.stderr, flush=True)
                raise
            if offered is not None:
                await events.send_first(active, read_offer(offered))
        await asyncio.sleep(1)


async def _run(config):
    """Sign once, serve loopback, and supervise polling and heartbeat as peers."""
    if config.key_file.is_relative_to(_ROOT) or config.transport_token_file.is_relative_to(_ROOT):
        raise ValueError(error_messages.CRED_PATH_IN_CHECKOUT)
    key = load_pem_private_key(read_configuration_file(str(config.key_file), 4096), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError(error_messages.ED25519_KEY_REQUIRED)
    transport_token = read_service_token(str(config.transport_token_file))
    ca = read_configuration_file(str(config.ca_file), 65536)
    async with node_channel(config.target, ca) as channel:
        client = RuntimeNodeClient(channel)
        token = await client.authenticate(config.runtime_uid, key)
        events = DotEvents(config.context_uid)
        try:
            service = uvicorn.Server(uvicorn.Config(_app(events, client, token, transport_token),
                host="127.0.0.1", port=config.port, access_log=False, log_config=None, proxy_headers=False,
                timeout_keep_alive=5, timeout_graceful_shutdown=5))
            async with asyncio.TaskGroup() as tasks:
                heartbeat = tasks.create_task(_heartbeat(client, token))
                poll = tasks.create_task(_poll(client, token, events))
                try:
                    await service.serve()
                finally:
                    heartbeat.cancel()
                    poll.cancel()
        finally:
            events._select(None)
            with suppress(grpc.RpcError):
                await client.disconnect(token)


def main():
    """Launch one adapter without logging payloads, callbacks or credentials."""
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("key-file", "ca-file", "transport-token-file"):
        parser.add_argument(f"--{flag}", required=True, type=Path)
    for flag in ("target", "runtime-uid", "context-uid"):
        parser.add_argument(f"--{flag}", required=True)
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("A valid loopback port is required")
    logging.disable(logging.CRITICAL)
    try:
        asyncio.run(_run(Configuration(args.target, str(identity(args.runtime_uid)), identity(args.context_uid),
            args.key_file.resolve(), args.ca_file.resolve(), args.transport_token_file.resolve(), args.port)))
    except KeyboardInterrupt:
        return
    except (Exception, SystemExit):
        raise SystemExit(error_messages.DOT_RUNTIME_STOPPED) from None


if __name__ == "__main__":
    main()
