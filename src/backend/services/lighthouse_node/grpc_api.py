"""Translate the approved native Runtime and protected Backend gRPC surfaces."""

from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
from secrets import compare_digest
from typing import TYPE_CHECKING
from uuid import UUID

import grpc
from google.protobuf.timestamp_pb2 import Timestamp
from lighthouse.node.administration.v1 import administration_pb2 as admin
from lighthouse.node.administration.v1 import administration_pb2_grpc as admin_rpc
from lighthouse.node.messaging.v1 import messaging_pb2_grpc as communication_rpc
from lighthouse.node.runtime.v1 import runtime_pb2 as runtime
from lighthouse.node.runtime.v1 import runtime_pb2_grpc as runtime_rpc
from pydantic import ValidationError

from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.registry import NodeUnavailableError, RegistryConflictError
from src.backend.domain.errors.runtime_participation import RuntimeAccessDeniedError
from src.backend.services.api.communication_wire import SERVER_SIZES
from src.backend.services.lighthouse_node.communication_grpc import OwnerCommunicationsRPC, RuntimeCommunicationsRPC
from src.backend.services.models.runtime_participation import RuntimeAuthentication

if TYPE_CHECKING:
    from src.backend.services.lighthouse_node.composition import NodeWorkers


def _uid(value: str) -> UUID:
    """Require canonical UUID wire encoding."""
    parsed = UUID(value)
    if str(parsed) != value:
        raise ValueError("Invalid identity")
    return parsed


def _token(value: str) -> str:
    """Place a finite bound on native Session bearer inputs."""
    if not 1 <= len(value) <= 256 or not value.isascii():
        raise ValueError("Invalid token")
    return value


def _stamp(value: datetime) -> Timestamp:
    """Translate UTC evidence into the standard protobuf Timestamp."""
    stamp = Timestamp()
    stamp.FromDatetime(value)
    return stamp


def _access(value) -> runtime.RuntimeAccess:
    """Serialize only the authenticated Runtime's own current access facts."""
    return runtime.RuntimeAccess(
        runtime_uid=str(value.runtime_uid), credential_uid=str(value.credential_uid),
        expires_datetime=_stamp(value.expires_datetime),
        connection_state=runtime.ConnectionState.Value("CONNECTION_STATE_" + value.connection_state.value),
    )


def _call(context, operation: Callable):
    """Translate authorized service outcomes without disclosing raw exceptions."""
    try:
        return operation()
    except (ValidationError, ValueError):
        context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Malformed Node request")
    except RuntimeAccessDeniedError:
        context.abort(grpc.StatusCode.UNAUTHENTICATED, "Current Runtime authority could not be established")
    except RegistryConflictError:
        context.abort(grpc.StatusCode.FAILED_PRECONDITION, "Runtime suspended transition changed")
    except (PersistenceError, NodeUnavailableError):
        context.abort(grpc.StatusCode.UNAVAILABLE, "Node authority is unavailable")


class _RuntimeRPC(runtime_rpc.RuntimeParticipationServiceServicer):
    """Run native Runtime operations with separately composed worker Services."""

    def __init__(self, workers: NodeWorkers) -> None:
        """Retain the worker factory, never a worker's Session."""
        self.workers = workers

    def BeginAuthentication(self, request, context):
        """Return one expiring challenge, not a Runtime Session."""
        def begin():
            """Map current authority into the exact challenge wire response."""
            value = self.workers.runtime_call(lambda service: service.begin_authentication(_uid(request.runtime_uid)))
            return runtime.BeginAuthenticationResponse(
                challenge_uid=str(value.uid), runtime_uid=str(value.runtime_uid),
                credential_uid=str(value.credential_uid), payload=value.payload,
                expires_datetime=_stamp(value.expires_datetime),
            )
        return _call(context, begin)

    def Authenticate(self, request, context):
        """Verify proof via the application service and return a transient token."""
        def authenticate():
            """Validate and translate the Runtime proof response on this worker."""
            if len(request.signature) != 64:
                raise ValueError("Invalid Ed25519 signature length")
            value = self.workers.runtime_call(lambda service: service.authenticate(RuntimeAuthentication(
                runtime_uid=_uid(request.runtime_uid), challenge_uid=_uid(request.challenge_uid),
                signature=request.signature,
            )))
            return runtime.AuthenticateResponse(
                runtime_uid=str(value.runtime_uid), credential_uid=str(value.credential_uid),
                session_token=value.token.get_secret_value(), expires_datetime=_stamp(value.expires_datetime),
                heartbeat_interval_seconds=value.heartbeat_interval_seconds,
            )
        return _call(context, authenticate)

    def GetAccess(self, request, context):
        """Return current access for the presented Session only."""
        return _call(context, lambda: runtime.GetAccessResponse(access=_access(
            self.workers.runtime_call(lambda service: service.get_access(_token(request.session_token))),
        )))

    def Heartbeat(self, request, context):
        """Renew only the current eligible Session."""
        return _call(context, lambda: runtime.HeartbeatResponse(access=_access(
            self.workers.runtime_call(lambda service: service.heartbeat(_token(request.session_token))),
        )))

    def Disconnect(self, request, context):
        """Mark voluntary disconnect without creating a new Session."""
        return _call(context, lambda: runtime.DisconnectResponse(access=_access(
            self.workers.runtime_call(lambda service: service.disconnect(_token(request.session_token))),
        )))


class _BackendRPC(admin_rpc.NodeAdministrationServiceServicer):
    """Keep Backend service authentication distinct from Runtime proof."""

    def __init__(self, workers: NodeWorkers, token: bytes) -> None:
        """Retain the expected protected credential only in the native process."""
        self.workers = workers
        self._authorization = b"Bearer " + token

    def _authorize(self, context) -> None:
        """Verify exactly one Backend bearer before any external I/O."""
        values = [value for key, value in context.invocation_metadata() if key == "authorization"]
        if len(values) != 1 or not compare_digest(values[0].encode(), self._authorization):
            context.abort(grpc.StatusCode.UNAUTHENTICATED, "Backend service authentication required")

    def GetStatus(self, request, context):
        """Return read-only availability diagnostics to the Backend service."""
        self._authorize(context)
        value = self.workers.status()
        result = admin.GetStatusResponse(ready=value.ready, postgres_ready=value.postgres_ready,
            redis_ready=value.redis_ready, interfaces_ready=value.interfaces_ready, detail=value.detail)
        if value.node is not None:
            result.node.uid, result.node.machine_uid = str(value.node.uid), str(value.node.machine_uid)
        if value.desired_mode is not None:
            result.desired_mode = admin.NodeAvailability.Value("NODE_AVAILABILITY_" + value.desired_mode.value)
        return result

    def GetPossession(self, request, context):
        """Return current stored proof only to the authenticated Backend service."""
        self._authorize(context)

        def proof():
            """Map absent proof without mistaking backend failure for absence."""
            value = self.workers.availability_call(lambda service: service.get_possession(
                _uid(request.runtime_uid), _uid(request.credential_uid),
            ))
            if value is None:
                return admin.GetPossessionResponse()
            return admin.GetPossessionResponse(possession=admin.RuntimePossession(
                runtime_uid=str(value.runtime_uid), credential_uid=str(value.credential_uid),
                established_datetime=_stamp(value.established_datetime),
            ))
        return _call(context, proof)

    def ClearRuntimeAuthority(self, request, context):
        """Clear one confirmed suspended Runtime through the trusted Backend boundary."""
        self._authorize(context)

        def clear():
            """Validate the exact transition and echo it only after cleanup."""
            runtime_uid = _uid(request.runtime_uid)
            if not request.HasField("suspended_datetime") or request.suspended_datetime.nanos % 1000:
                raise ValueError("Invalid suspended transition time")
            stamp = request.suspended_datetime.ToDatetime(tzinfo=UTC)
            self.workers.runtime_call(lambda service: service.clear_runtime_authority(runtime_uid, stamp))
            return admin.ClearRuntimeAuthorityResponse(runtime_uid=str(runtime_uid), suspended_datetime=_stamp(stamp))

        return _call(context, clear)


@contextmanager
def grpc_listener(workers: NodeWorkers, address: str, *, certificate: bytes, key: bytes, token: bytes) -> Iterator[int]:
    """Start the TLS listener with bounded writes and drain workers on shutdown."""
    with ThreadPoolExecutor(max_workers=8) as executor:
        server = grpc.server(executor, maximum_concurrent_rpcs=16, options=(
            *SERVER_SIZES, ("grpc.enable_retries", 0),
        ))
        runtime_rpc.add_RuntimeParticipationServiceServicer_to_server(_RuntimeRPC(workers), server)
        admin_rpc.add_NodeAdministrationServiceServicer_to_server(_BackendRPC(workers, token), server)
        communication_rpc.add_RuntimeMessagingServiceServicer_to_server(RuntimeCommunicationsRPC(workers), server)
        communication_rpc.add_OwnerCommunicationsServiceServicer_to_server(OwnerCommunicationsRPC(workers, token), server)
        port = server.add_secure_port(address, grpc.ssl_server_credentials(((key, certificate),)))
        server.start()
        try:
            yield port
        finally:
            server.stop(0).wait(timeout=6)
