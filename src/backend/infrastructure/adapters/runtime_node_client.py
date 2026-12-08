"""Call the approved Runtime Node APIs over verified TLS from native host code."""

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
from src.backend.domain.runtime_observation import ObservationSource, OperationalState
from src.backend.services.api.communication_wire import CLIENT_SIZES
from src.backend.services.models.communications import RPC_TIMEOUT_SECONDS


HOST_TOKEN_ENV = "LIGHTHOUSE_CODEX_RUNTIME_SESSION"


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
        return authenticated.session_token

    async def heartbeat(self, token: str) -> None:
        """Renew exactly the current Session; no signing or model involvement."""
        await self._participation.Heartbeat(runtime.HeartbeatRequest(session_token=token), timeout=RPC_TIMEOUT_SECONDS)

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
        """Claim once using the actual managed context and native integration guarantee."""
        response = await self.call("TakeNext", messaging.TakeNextRequest(
            host_context_ref=host_context_ref, idempotent_acceptance=idempotent_acceptance,
        ), token)
        return response.offer if response.HasField("offer") else None

    async def confirm_delivery(self, message_uid: str, correlation_uid: str, token: str) -> bool:
        """Report positive host evidence once without treating failure as non-acceptance."""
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
        return await getattr(self._messages, method)(
            request, timeout=RPC_TIMEOUT_SECONDS, metadata=(("authorization", "Bearer " + token),),
        )
