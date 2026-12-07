"""Proxy authenticated native Owner communications to the Node without SQL I/O."""

from collections.abc import Mapping
from contextlib import contextmanager
from threading import Lock

import grpc
from lighthouse.backend.communications.v1 import communications_pb2 as owner_wire
from lighthouse.backend.communications.v1 import communications_pb2_grpc as owner_rpc
from lighthouse.node.messaging.v1 import messaging_pb2 as node_wire
from lighthouse.node.messaging.v1.messaging_pb2_grpc import OwnerCommunicationsServiceStub

from src.backend.domain.errors import messages as error_messages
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
        raise ValueError(error_messages.INCOMPLETE_NODE_COMMUNICATION_CONFIGURATION)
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
            context.abort(grpc.StatusCode.DEADLINE_EXCEEDED, error_messages.NODE_REQUEST_DEADLINE_HAS_ELAPSED)
        try:
            return getattr(self.stub, method)(request, timeout=timeout, metadata=self._metadata)
        except grpc.RpcError as error:
            code = error.code()
            known = {
                grpc.StatusCode.INVALID_ARGUMENT: error_messages.INVALID_COMMUNICATION_REQUEST,
                grpc.StatusCode.PERMISSION_DENIED: error_messages.COMMUNICATION_IS_NOT_AUTHORIZED,
                grpc.StatusCode.NOT_FOUND: error_messages.REQUESTED_COMMUNICATION_IS_NOT_AVAILABLE,
                grpc.StatusCode.ALREADY_EXISTS: error_messages.MESSAGE_UID_IDENTIFIES_A_DIFFERENT_MESSAGE,
                grpc.StatusCode.RESOURCE_EXHAUSTED: error_messages.RESPONSE_EXCEEDS_THE_LIMIT_REQUEST_FEWER_RECORDS,
            }
            if method == "RequestOwnerRetry" and code == grpc.StatusCode.FAILED_PRECONDITION:
                context.abort(code, error_messages.MESSAGE_IS_NOT_ELIGIBLE_FOR_A_SAFE_RETRY)
            if method == "GetOwnerChanges" and code == grpc.StatusCode.FAILED_PRECONDITION:
                context.abort(code, error_messages.CONVERSATION_VIEW_CHANGED_REPLAY_FROM_AN_EMPTY_CURSOR)
            if code in known:
                context.abort(code, known[code])
            if mutation:
                context.set_trailing_metadata((("lighthouse-outcome-unknown", "true"),))
            context.abort(grpc.StatusCode.UNAVAILABLE, error_messages.NODE_COMMUNICATION_OUTCOME_COULD_NOT_BE_CONFIRMED)


    def watch(self, context, request):
        """Proxy one protected finite stream and cancel upstream on downstream exit."""
        remaining = context.time_remaining()
        timeout = min(60, remaining) if remaining is not None else 60
        if timeout <= 0:
            context.abort(grpc.StatusCode.DEADLINE_EXCEEDED, error_messages.WATCH_DEADLINE_ELAPSED)
        upstream = self.stub.WatchOwnerChanges(request, metadata=self._metadata, timeout=timeout)
        if not context.add_callback(upstream.cancel):
            upstream.cancel()
            return
        try:
            upstream.initial_metadata()
            if context.is_active():
                context.send_initial_metadata(())
            item = next(upstream, None)
            if item is None or not context.is_active():
                return
            response = owner_wire.WatchChangesResponse(page=item.page)
            if response.ByteSize() > MAX_RESPONSE_BYTES:
                context.abort(grpc.StatusCode.RESOURCE_EXHAUSTED, error_messages.RESPONSE_EXCEEDS_THE_LIMIT_REQUEST_FEWER_RECORDS)
            yield response
        except grpc.RpcError as error:
            if context.is_active():
                known = {
                    grpc.StatusCode.FAILED_PRECONDITION: error_messages.CONVERSATION_VIEW_CHANGED_REPLAY_FROM_AN_EMPTY_CURSOR,
                    grpc.StatusCode.INVALID_ARGUMENT: error_messages.INVALID_COMMUNICATION_REQUEST,
                    grpc.StatusCode.NOT_FOUND: error_messages.REQUESTED_COMMUNICATION_IS_NOT_AVAILABLE,
                    grpc.StatusCode.RESOURCE_EXHAUSTED: error_messages.RESPONSE_EXCEEDS_THE_LIMIT_REQUEST_FEWER_RECORDS,
                    grpc.StatusCode.DEADLINE_EXCEEDED: error_messages.WATCH_DEADLINE_ELAPSED,
                }
                code = error.code()
                context.abort(code if code in known else grpc.StatusCode.UNAVAILABLE,
                              known.get(code, error_messages.NODE_CONVERSATION_WATCH_UNAVAILABLE))
        finally:
            upstream.cancel()


class NativeCommunicationsRPC(owner_rpc.CommunicationsServiceServicer):
    """Gate Node proxy operations at the same verified native Owner boundary."""

    def __init__(self, authorize, node: NodeOwnerClient | None, unary_guard=None) -> None:
        """Inject only the native gate and Node transport, not a repository."""
        self._authorize = authorize
        self._node = node
        self._unary = unary_guard if unary_guard is not None else Lock()
        self._watch = Lock()

    def _call(self, context, method, request, *, mutation=False):
        """Authenticate before Network I/O and fail closed if no Node is wired."""
        self._authorize(context)
        if self._node is None:
            context.abort(grpc.StatusCode.UNAVAILABLE, error_messages.NODE_COMMUNICATIONS_ARE_NOT_CONFIGURED)
        with self._unary:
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
            context.abort(grpc.StatusCode.RESOURCE_EXHAUSTED, error_messages.RESPONSE_EXCEEDS_THE_LIMIT_REQUEST_FEWER_RECORDS)
        return response

    def GetChanges(self, request, context):
        """Read one authorized replay page without launching a watch."""
        result = self._call(context, "GetOwnerChanges", node_wire.GetOwnerChangesRequest(
            project_uid=request.project_uid, cursor=request.cursor, limit=request.limit,
        ))
        response = owner_wire.GetChangesResponse(page=result.page)
        if response.ByteSize() > MAX_RESPONSE_BYTES:
            context.abort(grpc.StatusCode.RESOURCE_EXHAUSTED, error_messages.RESPONSE_EXCEEDS_THE_LIMIT_REQUEST_FEWER_RECORDS)
        return response

    def WatchChanges(self, request, context):
        """Keep one watch independent from serialized native unary operations."""
        self._authorize(context)
        if self._node is None:
            context.abort(grpc.StatusCode.UNAVAILABLE, error_messages.NODE_COMMUNICATIONS_ARE_NOT_CONFIGURED)
        if not self._watch.acquire(blocking=False):
            context.abort(grpc.StatusCode.RESOURCE_EXHAUSTED, error_messages.ANOTHER_CONVERSATION_WATCH_IS_ALREADY_ACTIVE)
        try:
            yield from self._node.watch(context, node_wire.WatchOwnerChangesRequest(
                project_uid=request.project_uid, cursor=request.cursor, limit=request.limit,
            ))
        finally:
            self._watch.release()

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
