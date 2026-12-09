"""Call the approved Runtime Node APIs over verified TLS from native host code."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import grpc
from lighthouse.common.v1 import communication_pb2 as communication_wire
from lighthouse.common.v1 import node_pb2 as observation_wire
from lighthouse.node.messaging.v1 import messaging_pb2 as messaging
from lighthouse.node.messaging.v1.messaging_pb2_grpc import RuntimeMessagingServiceStub
from lighthouse.node.runtime.v1 import runtime_pb2 as runtime
from lighthouse.node.runtime.v1.runtime_pb2_grpc import RuntimeParticipationServiceStub

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.messaging import DeliveryUnavailableError, SubmissionUncertainError
from src.backend.domain.runtime_observation import ObservationSource, OperationalState
from src.backend.infrastructure.adapters.runtime_tool_errors import definite_submit_rejection, submit_outcome_unknown
from src.backend.services.api.communication_wire import CLIENT_SIZES
from src.backend.services.models.communications import RPC_TIMEOUT_SECONDS


HOST_TOKEN_ENV = "LIGHTHOUSE_RUNTIME_SESSION"
_NATIVE_READS = frozenset({"GetProjectContext", "GetSentStatus", "GetConversation"})
_TRANSIENT = frozenset({grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED})
_RETRY_DELAYS = (0.25, 0.75)
_RECOVERY_SECONDS = 30


def _claim_rolled_back(error: grpc.RpcError) -> bool:
    """Require positive, uncontested Node evidence for retrying a failed claim."""
    if error.code() is not grpc.StatusCode.UNAVAILABLE:
        return False
    trailers = getattr(error, "trailing_metadata", lambda: ())() or ()
    return ({value for key, value in trailers if key == "lighthouse-claim-rolled-back"} == {"true"}
            and submit_outcome_unknown(error) is not True)


def _accepted_submit(request, response) -> bool:
    """Accept only an authoritative Envelope for the exact immutable Message."""
    if not isinstance(response, messaging.SubmitMessageResponse) or not response.HasField("envelope"):
        return False
    envelope = response.envelope
    if (not request.HasField("message") or not envelope.HasField("message")
            or envelope.message != request.message or not envelope.HasField("accepted_datetime")
            or envelope.status not in (communication_wire.MESSAGE_STATUS_PENDING,
                                       communication_wire.MESSAGE_STATUS_DELIVERED,
                                       communication_wire.MESSAGE_STATUS_READ)):
        return False
    try:
        envelope.accepted_datetime.ToDatetime()
    except (ValueError, OverflowError):
        return False
    return True


async def _bounded_call(operation, request, *, method: str = "", metadata=()):
    """Use one deadline across retries and retain earlier Submit uncertainty."""
    clock = asyncio.get_running_loop().time
    deadline = clock() + _RECOVERY_SECONDS
    uncertain = False
    for attempt in range(len(_RETRY_DELAYS) + 1):
        try:
            response = await operation(request, timeout=min(RPC_TIMEOUT_SECONDS, max(0, deadline - clock())),
                                       metadata=metadata)
            if method == "SubmitMessage" and not _accepted_submit(request, response):
                raise SubmissionUncertainError()
            return response
        except grpc.RpcError as error:
            retry = error.code() in _TRANSIENT
            if method == "TakeNext":
                retry = _claim_rolled_back(error)
            elif method == "SubmitMessage":
                declared = submit_outcome_unknown(error)
                rejected = definite_submit_rejection(error)
                uncertain |= declared is True or (declared is None and not rejected)
                retry = (not rejected and error.code() is not grpc.StatusCode.CANCELLED
                         and (retry or declared is True))
            if retry and attempt < len(_RETRY_DELAYS):
                delay = _RETRY_DELAYS[attempt]
                if clock() + delay < deadline:
                    await asyncio.sleep(delay)
                    if clock() < deadline:
                        continue
            if uncertain:
                raise SubmissionUncertainError() from None
            raise


@asynccontextmanager
async def node_channel(target: str, ca: bytes) -> AsyncIterator[grpc.aio.Channel]:
    """Open a verified local Node connection without proxy or automatic retry."""
    host, colon, port = target.rpartition(":")
    if host not in ("localhost", "127.0.0.1", "[::1]") or not colon or not port.isdecimal() or not 1 <= int(port) <= 65_535:
        raise ValueError(error_messages.CODEX_NODE_LOOPBACK_REQUIRED)
    async with grpc.aio.secure_channel(target, grpc.ssl_channel_credentials(ca), options=(
        *CLIENT_SIZES, ("grpc.enable_retries", 0), ("grpc.enable_http_proxy", 0),
    )) as channel:
        yield channel


class RuntimeNodeClient:
    """Keep the one current Runtime bearer and private signing key out of tools."""

    def __init__(self, channel: grpc.aio.Channel) -> None:
        """Reuse the approved generated Runtime services."""
        self._participation = RuntimeParticipationServiceStub(channel)
        self._messages = RuntimeMessagingServiceStub(channel)

    async def authenticate(self, runtime_uid: str, key: Ed25519PrivateKey) -> str:
        """Sign the Node's exact challenge bytes and authenticate once."""
        challenge = await self._participation.BeginAuthentication(
            runtime.BeginAuthenticationRequest(runtime_uid=runtime_uid), timeout=RPC_TIMEOUT_SECONDS,
        )
        if challenge.runtime_uid != runtime_uid or not challenge.payload:
            raise ValueError(error_messages.NODE_CHALLENGE_MISMATCH)
        authenticated = await self._participation.Authenticate(
            runtime.AuthenticateRequest(
                runtime_uid=runtime_uid, challenge_uid=challenge.challenge_uid, signature=key.sign(challenge.payload),
            ), timeout=RPC_TIMEOUT_SECONDS,
        )
        if (authenticated.runtime_uid != runtime_uid or authenticated.credential_uid != challenge.credential_uid
                or authenticated.heartbeat_interval_seconds != 15 or not authenticated.session_token):
            raise ValueError(error_messages.NODE_SESSION_MISMATCH)
        # TODO(#237): Keep automatic reauthentication and supervision deferred.
        # Rebind heartbeat, polling, tool and stdio consumers together with the same
        # Runtime/context; never replay work, replace a live Session blindly, or
        # override suspension/revocation, deliberate stops or reconciliation.
        return authenticated.session_token

    async def heartbeat(self, token: str) -> None:
        """Renew exactly the current Session; no signing or model involvement."""
        await _bounded_call(self._participation.Heartbeat, runtime.HeartbeatRequest(session_token=token))

    async def report_observation(self, token: str, state: OperationalState, source: ObservationSource) -> None:
        """Submit native state without feeding report outcomes to model or heartbeat."""
        await self._participation.ReportObservation(runtime.ReportObservationRequest(session_token=token,
            state=observation_wire.OperationalState.Value("OPERATIONAL_STATE_" + state.value),
            source=observation_wire.ObservationSource.Value("OBSERVATION_SOURCE_" + source.value),
        ), timeout=2)

    async def disconnect(self, token: str) -> None:
        """Report voluntary disconnection without creating a new Session."""
        await self._participation.Disconnect(runtime.DisconnectRequest(session_token=token), timeout=3)

    async def take_next(self, token: str, *, host_context_ref: str = "", idempotent_acceptance: bool = False):
        """Claim using the actual context; retry only after explicit Node rollback evidence."""
        try:
            response = await self.call("TakeNext", messaging.TakeNextRequest(
                host_context_ref=host_context_ref, idempotent_acceptance=idempotent_acceptance,
            ), token)
        except grpc.RpcError as error:
            if error.code() in _TRANSIENT | {grpc.StatusCode.INTERNAL, grpc.StatusCode.UNKNOWN, grpc.StatusCode.CANCELLED}:
                raise DeliveryUnavailableError(error_messages.DELIVERY_CLAIM_UNCONFIRMED) from None
            raise
        return response.offer if response.HasField("offer") else None

    async def confirm_delivery(self, message_uid: str, correlation_uid: str, token: str) -> bool:
        """Retry exact host evidence, never the host input, and keep failures unconfirmed."""
        try:
            response = await self.call("ConfirmDelivery", messaging.ConfirmDeliveryRequest(
                message_uid=message_uid, correlation_uid=correlation_uid,
            ), token)
        except grpc.RpcError:
            return False
        return (response.envelope.message.uid == message_uid and response.envelope.status in (
            communication_wire.MESSAGE_STATUS_DELIVERED, communication_wire.MESSAGE_STATUS_READ,
        ))

    async def call(self, method: str, request, token: str):
        """Translate only the approved Runtime RPCs with the inherited bearer."""
        if not 1 <= len(token) <= 256 or not token.isascii() or any(char.isspace() for char in token):
            raise ValueError(error_messages.SESSION_UNAVAILABLE)
        operation = getattr(self._messages, method)
        metadata = (("authorization", "Bearer " + token),)
        if method in {"TakeNext", "ConfirmDelivery", "SubmitMessage"} or method in _NATIVE_READS:
            return await _bounded_call(operation, request, method=method, metadata=metadata)
        return await operation(request, timeout=RPC_TIMEOUT_SECONDS, metadata=metadata)
