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
from lighthouse.common.v1 import node_pb2 as node_wire
from lighthouse.node.administration.v1 import administration_pb2 as admin
from lighthouse.node.administration.v1 import administration_pb2_grpc as admin_rpc
from lighthouse.node.messaging.v1 import messaging_pb2_grpc as communication_rpc
from lighthouse.node.runtime.v1 import runtime_pb2 as runtime
from lighthouse.node.runtime.v1 import runtime_pb2_grpc as runtime_rpc
from pydantic import ValidationError

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.administration import OwnerAuthority
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.registry import NodeUnavailableError, RegistryConflictError, RegistryNotFoundError
from src.backend.domain.errors.runtime_participation import ObservationUnavailableError, RuntimeAccessDeniedError
from src.backend.domain.node_status import NodeAvailability
from src.backend.domain.runtime_observation import ObservationSource, OperationalState, RuntimeObservation
from src.backend.services.api.communication_wire import SERVER_SIZES
from src.backend.services.lighthouse_node.communication_grpc import OwnerCommunicationsRPC, RuntimeCommunicationsRPC
from src.backend.services.models.runtime_participation import RuntimeAuthentication, RuntimeObservationReport

if TYPE_CHECKING:
    from src.backend.services.lighthouse_node.composition import NodeWorkers


def _uid(value: str) -> UUID:
    """Require canonical UUID wire encoding."""
    parsed = UUID(value)
    if str(parsed) != value:
        raise ValueError(error_messages.INVALID_IDENTITY)
    return parsed


def _token(value: str) -> str:
    """Place a finite bound on native Session bearer inputs."""
    if not 1 <= len(value) <= 256 or not value.isascii():
        raise ValueError(error_messages.INVALID_TOKEN)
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


def _call(context, operation: Callable, *, mutation: bool = False):
    """Translate authorized service outcomes without disclosing raw exceptions."""
    try:
        return operation()
    except (ValidationError, ValueError):
        context.abort(grpc.StatusCode.INVALID_ARGUMENT, error_messages.MALFORMED_NODE_REQUEST)
    except RuntimeAccessDeniedError:
        context.abort(grpc.StatusCode.UNAUTHENTICATED, error_messages.CURRENT_RUNTIME_AUTHORITY_COULD_NOT_BE_ESTABLISHED)
    except RegistryConflictError:
        context.abort(grpc.StatusCode.FAILED_PRECONDITION, error_messages.RUNTIME_SUSPENDED_TRANSITION_CHANGED)
    except RegistryNotFoundError:
        context.abort(grpc.StatusCode.NOT_FOUND, error_messages.REGISTERED_LOCAL_IDENTITY_NOT_FOUND)
    except ObservationUnavailableError:
        context.abort(grpc.StatusCode.UNAVAILABLE, error_messages.RUNTIME_OBSERVATION_IS_UNAVAILABLE)
    except PersistenceError as error:
        if mutation and error.outcome_unknown:
            context.set_trailing_metadata((("lighthouse-outcome-unknown", "true"),))
        context.abort(grpc.StatusCode.UNAVAILABLE, error_messages.NODE_AUTHORITY_IS_UNAVAILABLE)
    except NodeUnavailableError:
        context.abort(grpc.StatusCode.UNAVAILABLE, error_messages.NODE_AUTHORITY_IS_UNAVAILABLE)


def _status(value) -> admin.GetStatusResponse:
    """Project stored intent separately from observed dependency readiness."""
    result = admin.GetStatusResponse(ready=value.ready, postgres_ready=value.postgres_ready,
        redis_ready=value.redis_ready, interfaces_ready=value.interfaces_ready, detail=value.detail)
    if value.node is not None:
        result.node.uid, result.node.machine_uid = str(value.node.uid), str(value.node.machine_uid)
    if value.desired_mode is not None:
        result.desired_mode = admin.NodeAvailability.Value("NODE_AVAILABILITY_" + value.desired_mode.value)
    return result


def _observation(value: RuntimeObservation) -> node_wire.RuntimeObservation:
    """Expose only the stamped Runtime observation, never native Session material."""
    return node_wire.RuntimeObservation(runtime_uid=str(value.runtime_uid),
        state=node_wire.OperationalState.Value("OPERATIONAL_STATE_" + value.state.value),
        source=node_wire.ObservationSource.Value("OBSERVATION_SOURCE_" + value.source.value),
        observed_datetime=_stamp(value.observed_datetime))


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
                raise ValueError(error_messages.INVALID_ED25519_SIGNATURE_LENGTH)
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

    def ReportObservation(self, request, context):
        """Accept an integration-declared report only from its exact current Session."""
        def report():
            """Resolve Node-stamped values; the caller supplies only state and source."""
            if not request.HasField("state") or not request.HasField("source"):
                raise ValueError(error_messages.OBSERVATION_STATE_SOURCE_ARE_REQUIRED)
            state = OperationalState(node_wire.OperationalState.Name(request.state).removeprefix("OPERATIONAL_STATE_"))
            source = ObservationSource(node_wire.ObservationSource.Name(request.source).removeprefix("OBSERVATION_SOURCE_"))
            value = self.workers.runtime_call(lambda service: service.report_observation(
                RuntimeObservationReport(state=state, source=source), token=_token(request.session_token),
            ))
            return runtime.ReportObservationResponse(observation=_observation(value))

        return _call(context, report)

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
            context.abort(grpc.StatusCode.UNAUTHENTICATED, error_messages.BACKEND_SERVICE_AUTHENTICATION_REQUIRED)

    def GetStatus(self, request, context):
        """Return read-only availability diagnostics to the Backend service."""
        self._authorize(context)
        return _status(self.workers.status())

    def SetMode(self, request, context):
        """Persist desired operation mode without using or resetting a Runtime Session."""
        self._authorize(context)

        def set_mode():
            """Apply the authorized intent and project the independent readiness result."""
            if not request.HasField("desired_mode"):
                raise ValueError(error_messages.DESIRED_MODE_IS_REQUIRED)
            mode = NodeAvailability(admin.NodeAvailability.Name(request.desired_mode).removeprefix("NODE_AVAILABILITY_"))
            result = self.workers.availability_call(lambda service: service.set_mode(mode, owner=OwnerAuthority()))
            return admin.SetModeResponse(status=_status(result))

        return _call(context, set_mode, mutation=True)

    def GetObservations(self, request, context):
        """Return only bounded, local Owner diagnostics from the trusted Backend."""
        self._authorize(context)

        def read():
            """Convert optional connection and evidence without filling missing values."""
            if len(request.runtime_uids) > 100:
                raise ValueError(error_messages.TOO_MANY_RUNTIME_IDENTITIES)
            values = self.workers.runtime_call(lambda service: service.observations(
                tuple(_uid(uid) for uid in request.runtime_uids), owner=OwnerAuthority(),
            ))
            response = admin.GetObservationsResponse()
            for value in values:
                row = response.runtimes.add(runtime_uid=str(value.runtime_uid), stale=value.stale,
                    operational_state=node_wire.OperationalState.Value("OPERATIONAL_STATE_" + value.operational_state.value))
                if value.connection_state is not None:
                    row.connection_state = runtime.ConnectionState.Value("CONNECTION_STATE_" + value.connection_state.value)
                if value.observation is not None:
                    row.observation.CopyFrom(_observation(value.observation))
            return response

        return _call(context, read)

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
                raise ValueError(error_messages.INVALID_SUSPENDED_TRANSITION_TIME)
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
