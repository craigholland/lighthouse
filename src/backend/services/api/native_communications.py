"""Proxy authenticated native Owner communications to the Node without SQL I/O."""

from collections.abc import Mapping
from contextlib import contextmanager

import grpc
from lighthouse.backend.communications.v1 import communications_pb2 as owner_wire
from lighthouse.backend.communications.v1 import communications_pb2_grpc as owner_rpc
from lighthouse.node.messaging.v1 import messaging_pb2 as node_wire
from lighthouse.node.messaging.v1.messaging_pb2_grpc import OwnerCommunicationsServiceStub

from src.backend.infrastructure.adapters.node_proof import read_configuration_file, read_service_token
from src.backend.services.api.communication_wire import CLIENT_SIZES
from src.backend.services.models.communications import MAX_RESPONSE_BYTES, RPC_TIMEOUT_SECONDS


@contextmanager
def node_owner_client(environment: Mapping[str, str]):
    """Use the existing explicit trust/Backend bearer configuration for Node RPCs."""
    prefix = "LIGHTHOUSE_NODE_PROOF_"
    target, ca_path, token_path = (environment.get(prefix + name, "") for name in ("TARGET", "CA_FILE", "TOKEN_FILE"))
    if not any((target, ca_path, token_path)):
        yield None
        return
    if not all((target, ca_path, token_path)) or "/" in target or ":" not in target:
        raise ValueError("Incomplete Node communication configuration")
    trust = read_configuration_file(ca_path, 65_536)
    token = read_service_token(token_path).decode("ascii")
    with grpc.secure_channel(target, grpc.ssl_channel_credentials(trust), options=(
        *CLIENT_SIZES, ("grpc.enable_retries", 0), ("grpc.enable_http_proxy", 0),
    )) as channel:
        yield NodeOwnerClient(channel, token)


class NodeOwnerClient:
    """Submit explicitly authenticated, finite, non-retried Node calls."""

    def __init__(self, channel: grpc.Channel, service_token: str) -> None:
        """Keep credentials out of requests and use the TLS channel only."""
        self.stub = OwnerCommunicationsServiceStub(channel)
        self._metadata = (("authorization", "Bearer " + service_token),)

    def call(self, context, method: str, request, *, mutation: bool = False):
        """Translate upstream errors and preserve uncertainty after mutating I/O."""
        deadline = context.time_remaining()
        timeout = min(RPC_TIMEOUT_SECONDS, deadline) if deadline is not None else RPC_TIMEOUT_SECONDS
        if timeout <= 0:
            context.abort(grpc.StatusCode.DEADLINE_EXCEEDED, "Node request deadline has elapsed")
        try:
            return getattr(self.stub, method)(request, timeout=timeout, metadata=self._metadata)
        except grpc.RpcError as error:
            code = error.code()
            known = {
                grpc.StatusCode.INVALID_ARGUMENT: "Invalid communication request",
                grpc.StatusCode.PERMISSION_DENIED: "Communication is not authorized",
                grpc.StatusCode.NOT_FOUND: "Requested communication is not available",
                grpc.StatusCode.ALREADY_EXISTS: "Message UID identifies a different Message",
                grpc.StatusCode.RESOURCE_EXHAUSTED: "Response exceeds the limit; request fewer records",
            }
            if method == "RequestOwnerRetry" and code == grpc.StatusCode.FAILED_PRECONDITION:
                context.abort(code, "Message is not eligible for a safe retry")
            if code in known:
                context.abort(code, known[code])
            if mutation:
                context.set_trailing_metadata((("lighthouse-outcome-unknown", "true"),))
            context.abort(grpc.StatusCode.UNAVAILABLE, "Node communication outcome could not be confirmed")


class NativeCommunicationsRPC(owner_rpc.CommunicationsServiceServicer):
    """Gate Node proxy operations at the same verified native Owner boundary."""

    def __init__(self, authorize, node: NodeOwnerClient | None) -> None:
        """Inject only the native gate and Node transport, not a repository."""
        self._authorize = authorize
        self._node = node

    def _call(self, context, method, request, *, mutation=False):
        """Authenticate before Network I/O and fail closed if no Node is wired."""
        self._authorize(context)
        if self._node is None:
            context.abort(grpc.StatusCode.UNAVAILABLE, "Node communications are not configured")
        return self._node.call(context, method, request, mutation=mutation)

    def PrepareMessage(self, request, context):
        """Forward a draft without an acceptance write."""
        result = self._call(context, "PrepareOwnerMessage", node_wire.PrepareOwnerMessageRequest(draft=request.draft))
        return owner_wire.PrepareMessageResponse(message=result.message)

    def SubmitMessage(self, request, context):
        """Forward the original message without an automatic retry."""
        result = self._call(context, "SubmitOwnerMessage", node_wire.SubmitOwnerMessageRequest(message=request.message),
                            mutation=True)
        return owner_wire.SubmitMessageResponse(envelope=result.envelope)

    def GetConversation(self, request, context):
        """Forward complete retained history with its finite size bound."""
        result = self._call(context, "GetOwnerConversation", node_wire.GetOwnerConversationRequest(
            project_uid=request.project_uid, limit=request.limit,
        ))
        response = owner_wire.GetConversationResponse(entries=result.entries)
        if response.ByteSize() > MAX_RESPONSE_BYTES:
            context.abort(grpc.StatusCode.RESOURCE_EXHAUSTED, "Response exceeds the limit; request fewer records")
        return response

    def MarkRead(self, request, context):
        """Forward explicit Owner viewing with no guessed receipt."""
        result = self._call(context, "MarkOwnerRead", node_wire.MarkOwnerReadRequest(message_uid=request.message_uid),
                            mutation=True)
        return owner_wire.MarkReadResponse(envelope=result.envelope)

    def RequestRetry(self, request, context):
        """Forward one explicit Owner retry under native and service authority."""
        result = self._call(context, "RequestOwnerRetry", node_wire.RequestOwnerRetryRequest(
            message_uid=request.message_uid,
        ), mutation=True)
        return owner_wire.RequestRetryResponse(envelope=result.envelope)
