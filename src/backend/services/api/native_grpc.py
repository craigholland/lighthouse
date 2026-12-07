"""Expose only the approved Owner registry and credential contracts over TLS."""

from collections.abc import Callable, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from secrets import compare_digest
from threading import Lock
from uuid import UUID

import grpc
from google.protobuf.timestamp_pb2 import Timestamp
from lighthouse.backend.node_administration.v1 import node_administration_pb2 as node_owner_wire
from lighthouse.backend.node_administration.v1 import node_administration_pb2_grpc as node_owner_rpc
from lighthouse.node.administration.v1 import administration_pb2 as node_wire
from lighthouse.backend.registry.v1 import registry_pb2 as registry
from lighthouse.backend.registry.v1 import registry_pb2_grpc as registry_rpc
from lighthouse.backend.runtime_credentials.v1 import runtime_credentials_pb2 as credentials
from lighthouse.backend.runtime_credentials.v1 import runtime_credentials_pb2_grpc as credential_rpc
from pydantic import ValidationError

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.administration import OwnerAuthority
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.project import ProjectNotFoundError
from src.backend.domain.errors.messaging import CommunicationDeniedError, CommunicationNotFoundError
from src.backend.domain.errors.registry import (
    CredentialDownloadUnavailableError, RegistryConflictError, RegistryNotFoundError,
    NodeUnavailableError, RuntimeKeyGenerationError,
)
from src.backend.infrastructure.adapters.runtime_keys import Ed25519RuntimeKeyGenerator
from src.backend.infrastructure.database.sqlalchemy.session import Database, RepositoryScope
from src.backend.services.contracts.runtime_credentials import RuntimeProofReader, RuntimeSessionControl
from src.backend.services.api.communication_wire import SERVER_SIZES, write_assignment, write_role
from src.backend.services.api.native_communications import NativeCommunicationsRPC, NodeOwnerClient, node_owner_client
from src.backend.services.models.project_participation import ProjectRoleCreate, RoleAssignmentCreate, RoleAssignmentReplace
from src.backend.services.project_participation_service import ProjectParticipationService
from lighthouse.backend.communications.v1 import communications_pb2_grpc as communication_rpc
from lighthouse.backend.participation.v1 import participation_pb2 as roles
from lighthouse.backend.participation.v1 import participation_pb2_grpc as roles_rpc
from src.backend.services.models.registry import AgentRegistration, LocalInstallationCreate, RegistryView, RuntimeRegistration
from src.backend.services.models.runtime_credentials import CredentialRedemption, CredentialSummary
from src.backend.services.registry_service import RegistryService
from src.backend.services.project_service import ProjectService
from src.backend.services.runtime_credential_service import RuntimeCredentialDownloads, RuntimeCredentialService


class _NativeServices:
    """Authorize the native client before opening a worker-owned session."""

    def __init__(self, database: Database, bearer: bytes, proof: RuntimeProofReader | None,
                 sessions: RuntimeSessionControl | None) -> None:
        """Hold process-owned download state independently of all Sessions."""
        self.database = database
        self.bearer = bearer
        self.proof = proof
        self.sessions = sessions
        self.unary_guard = Lock()
        self.downloads = RuntimeCredentialDownloads()
        self.keys = Ed25519RuntimeKeyGenerator()

    def authorize(self, context: grpc.ServicerContext, *, desktop=False) -> None:
        """Verify the native-client boundary before opening SQL or contacting Node."""
        supplied = [value for name, value in context.invocation_metadata() if name == "authorization"]
        if (len(supplied) != 1 or not isinstance(supplied[0], str)
                or not compare_digest(supplied[0].encode(), self.bearer)):
            if desktop:
                context.set_trailing_metadata((("lighthouse-code", "unauthenticated"),
                                               ("lighthouse-outcome-unknown", "false")))
            context.abort(grpc.StatusCode.UNAUTHENTICATED, error_messages.NATIVE_CLIENT_AUTHENTICATION_IS_REQUIRED)

    def call(self, context: grpc.ServicerContext, operation: Callable):
        """Run an authenticated RPC and map failures without diagnostic secrets."""
        self.authorize(context)
        try:
            with self.unary_guard, self.database.open() as scope:
                return operation(scope, OwnerAuthority())
        except (ValidationError, ValueError):
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, error_messages.INVALID_ENROLLMENT_INPUT)
        except CommunicationDeniedError:
            context.abort(grpc.StatusCode.PERMISSION_DENIED, error_messages.PARTICIPATION_IS_NOT_AUTHORIZED)
        except (RegistryNotFoundError, CommunicationNotFoundError, ProjectNotFoundError):
            context.abort(grpc.StatusCode.NOT_FOUND, error_messages.REGISTRY_IDENTITY_NOT_FOUND)
        except (RegistryConflictError, CredentialDownloadUnavailableError):
            context.abort(grpc.StatusCode.FAILED_PRECONDITION, error_messages.REFRESH_REGISTRY_STATE_BEFORE_DECIDING_WHETHER_TO_REPLACE)
        except PersistenceError as error:
            if error.outcome_unknown:
                context.set_trailing_metadata((("lighthouse-outcome-unknown", "true"),))
            context.abort(grpc.StatusCode.UNAVAILABLE, error_messages.REGISTRY_WRITE_OR_READ_COULD_NOT_BE_CONFIRMED)
        except NodeUnavailableError:
            context.abort(grpc.StatusCode.UNAVAILABLE, error_messages.NODE_AUTHORITY_CLEARING_COULD_NOT_BE_CONFIRMED)
        except RuntimeKeyGenerationError:
            context.abort(grpc.StatusCode.UNAVAILABLE, error_messages.RUNTIME_KEY_GENERATION_IS_UNAVAILABLE)
        except Exception:
            context.abort(grpc.StatusCode.INTERNAL, error_messages.NATIVE_ENROLLMENT_OPERATION_FAILED)

    def registry(self, scope: RepositoryScope) -> RegistryService:
        """Compose registry behavior from this synchronous call's capabilities."""
        return RegistryService(scope.registry, scope.transactions, scope.audit,
                               participation=scope.participation, sessions=self.sessions)

    def credentials(self, scope: RepositoryScope) -> RuntimeCredentialService:
        """Share private downloads across RPCs but never share worker Sessions."""
        return RuntimeCredentialService(scope.registry, scope.transactions, scope.audit, self.keys, self.downloads, proof=self.proof)


class _RegistryRPC(registry_rpc.RegistryServiceServicer):
    """Translate public native registry requests to existing service inputs."""

    def __init__(self, services: _NativeServices) -> None:
        """Retain the authenticated boundary."""
        self.services = services

    def InitializeLocalInstallation(self, request, context):
        """Initialize durable local identities from an explicit Owner action."""
        return self.services.call(context, lambda scope, owner: registry.InitializeLocalInstallationResponse(
            snapshot=_snapshot(self.services.registry(scope).initialize_local_installation(
                LocalInstallationCreate(machine_name=request.machine_name), owner=owner,
            )),
        ))

    def RegisterAgent(self, request, context):
        """Register one logical Agent."""
        return self.services.call(context, lambda scope, owner: registry.RegisterAgentResponse(
            snapshot=_snapshot(self.services.registry(scope).register_agent(
                AgentRegistration(name=request.name, description=request.description), owner=owner,
            )),
        ))

    def RegisterRuntime(self, request, context):
        """Register one Runtime under its retained Agent."""
        return self.services.call(context, lambda scope, owner: registry.RegisterRuntimeResponse(
            snapshot=_snapshot(self.services.registry(scope).register_runtime(
                RuntimeRegistration(agent_uid=_uid(request.agent_uid), name=request.name,
                                    integration_key=request.integration_key), owner=owner,
            )),
        ))

    def GetRegistry(self, request, context):
        """Return the registry without creating installation state."""
        return self.services.call(context, lambda scope, owner: registry.GetRegistryResponse(
            snapshot=_snapshot(self.services.registry(scope).snapshot()),
        ))


    def SuspendRuntime(self, request, context):
        """Suspend participation without releasing the Runtime role."""
        return self.services.call(context, lambda scope, owner: registry.SuspendRuntimeResponse(
            snapshot=_snapshot(self.services.registry(scope).suspend_runtime(_uid(request.runtime_uid), owner=owner)),
        ))

    def ReactivateRuntime(self, request, context):
        """Reopen participation only after targeted clearing is confirmed."""
        return self.services.call(context, lambda scope, owner: registry.ReactivateRuntimeResponse(
            snapshot=_snapshot(self.services.registry(scope).reactivate_runtime(_uid(request.runtime_uid), owner=owner)),
        ))

    def RetireRuntime(self, request, context):
        """Retire Runtime authority and close its assignment atomically."""
        return self.services.call(context, lambda scope, owner: registry.RetireRuntimeResponse(
            snapshot=_snapshot(self.services.registry(scope).retire_runtime(_uid(request.runtime_uid), owner=owner)),
        ))


class _CredentialRPC(credential_rpc.RuntimeCredentialServiceServicer):
    """Keep secret-bearing operations restricted to the authenticated native client."""

    def __init__(self, services: _NativeServices) -> None:
        """Retain the shared process state and scope factory."""
        self.services = services

    def GetSummary(self, request, context):
        """Return public facts without inferring possession."""
        return self.services.call(context, lambda scope, owner: credentials.GetSummaryResponse(
            summary=_summary(self.services.credentials(scope).summary(_uid(request.runtime_uid))),
        ))

    def IssueCredential(self, request, context):
        """Issue public authority and return one native-only redemption handle."""
        def issue(scope, owner):
            """Map the issued summary and one-use handle into the native response."""
            result = self.services.credentials(scope).issue(_uid(request.runtime_uid), owner=owner)
            return credentials.IssueCredentialResponse(summary=_summary(result.summary),
                download_handle=result.download_handle.get_secret_value(),
                expires_datetime=_timestamp(result.expires_datetime))

        return self.services.call(context, issue)

    def RedeemCredential(self, request, context):
        """Consume one redemption and transfer its PEM to native Rust only."""
        def redeem(scope, owner):
            """Translate a bound redemption and return the PEM only to the native caller."""
            result = self.services.credentials(scope).redeem(CredentialRedemption(
                runtime_uid=_uid(request.runtime_uid), credential_uid=_uid(request.credential_uid),
                download_handle=request.download_handle,
            ), owner=owner)
            return credentials.RedeemCredentialResponse(runtime_uid=str(result.runtime_uid),
                credential_uid=str(result.credential_uid), filename=result.filename,
                private_key_pem=result.private_key_pem.get_secret_value())

        return self.services.call(context, redeem)

    def ConfirmCredentialSaved(self, request, context):
        """Record a save without converting it into Node evidence."""
        return self.services.call(context, lambda scope, owner: credentials.ConfirmCredentialSavedResponse(
            summary=_summary(self.services.credentials(scope).confirm_saved(
                _uid(request.runtime_uid), _uid(request.credential_uid), owner=owner,
            )),
        ))

    def RevokeCredential(self, request, context):
        """Revoke current public authority without recovering any private key."""
        return self.services.call(context, lambda scope, owner: credentials.RevokeCredentialResponse(
            summary=_summary(self.services.credentials(scope).revoke(_uid(request.runtime_uid), owner=owner)),
        ))


class _ParticipationRPC(roles_rpc.ProjectParticipationServiceServicer):
    """Translate minimum Owner role and occupancy administration."""

    def __init__(self, services: _NativeServices) -> None:
        """Use the existing verified native client gate."""
        self.services = services

    @staticmethod
    def _service(scope):
        """Construct one Service with the worker's single transaction scope."""
        return ProjectParticipationService(scope.participation, scope.transactions, scope.audit)

    def CreateRole(self, request, context):
        """Create a role without inferring permissions or assignment."""
        return self.services.call(context, lambda scope, owner: roles.CreateRoleResponse(
            role=write_role(self._service(scope).create_role(ProjectRoleCreate(
                project_uid=_uid(request.project_uid), name=request.name, description=request.description,
                responsibilities=tuple(request.responsibilities), permissions=frozenset(request.permissions),
            ), owner=owner)),
        ))

    def AssignRole(self, request, context):
        """Assign an eligible Runtime without replacing another participant."""
        return self.services.call(context, lambda scope, owner: roles.AssignRoleResponse(
            assignment=write_assignment(self._service(scope).assign(RoleAssignmentCreate(
                project_role_uid=_uid(request.project_role_uid), runtime_uid=_uid(request.runtime_uid),
            ), owner=owner)),
        ))

    def GetParticipation(self, request, context):
        """Return retained role definitions and current Owner-visible assignments."""

        def snapshot(scope, owner):
            """Translate complete Owner participation without leaking credentials."""
            value = self._service(scope).snapshot(_uid(request.project_uid))
            return roles.GetParticipationResponse(
                project_uid=str(value.project_uid), roles=[write_role(role) for role in value.roles],
                assignments=[write_assignment(item) for item in value.assignments],
            )

        return self.services.call(context, snapshot)


    def ReleaseRole(self, request, context):
        """Retain and close an explicitly selected assignment."""
        return self.services.call(context, lambda scope, owner: roles.ReleaseRoleResponse(
            assignment=write_assignment(self._service(scope).release(_uid(request.assignment_uid), owner=owner)),
        ))

    def ReplaceRole(self, request, context):
        """Replace only the expected role assignment with a free Runtime."""
        return self.services.call(context, lambda scope, owner: roles.ReplaceRoleResponse(
            assignment=write_assignment(self._service(scope).replace_assignment(RoleAssignmentReplace(
                project_role_uid=_uid(request.project_role_uid), runtime_uid=_uid(request.runtime_uid),
                expected_assignment_uid=_uid(request.expected_assignment_uid),
            ), owner=owner)),
        ))

    @staticmethod
    def _projects(scope):
        """Compose a Project Service with audit in the same transaction scope."""
        return ProjectService(scope.projects, scope.transactions, scope.audit)

    def GetProjectLifecycle(self, request, context):
        """Read retained Project identity and administrative state."""
        def get(scope, owner):
            """Return the state from an authenticated Project Service read."""
            uid = _uid(request.project_uid)
            value = self._projects(scope).get(uid)
            if value is None:
                raise ProjectNotFoundError(uid)
            return roles.GetProjectLifecycleResponse(project_uid=str(value.uid),
                state=roles.ProjectState.Value("PROJECT_STATE_" + value.state.value))

        return self.services.call(context, get)

    def DeactivateProject(self, request, context):
        """Soft-deactivate without deleting Project identity, occupancy or history."""
        def deactivate(scope, owner):
            """Return the committed desired state without a second read."""
            uid = _uid(request.project_uid)
            self._projects(scope).delete(uid, owner=owner)
            return roles.DeactivateProjectResponse(project_uid=str(uid), state=roles.PROJECT_STATE_INACTIVE)

        return self.services.call(context, deactivate)

    def ReactivateProject(self, request, context):
        """Reactivate the retained Project without creating a new repository binding."""
        def reactivate(scope, owner):
            """Translate the committed state of the current Project."""
            value = self._projects(scope).reactivate(_uid(request.project_uid), owner=owner)
            return roles.ReactivateProjectResponse(project_uid=str(value.uid),
                state=roles.ProjectState.Value("PROJECT_STATE_" + value.state.value))

        return self.services.call(context, reactivate)


class _NodeAdministrationRPC(node_owner_rpc.NodeAdministrationServiceServicer):
    """Proxy Owner Node operations over verified TLS without administrative SQL."""

    def __init__(self, services: _NativeServices, node) -> None:
        """Reuse the native Owner gate and the serialized unary admission path."""
        self.services, self.node = services, node

    def _call(self, context, method, request, *, mutation=False):
        """Forward finite protected calls and keep unconfirmed mutations uncertain."""
        self.services.authorize(context)
        if self.node is None:
            context.abort(grpc.StatusCode.UNAVAILABLE, error_messages.NODE_ADMINISTRATION_IS_NOT_CONFIGURED)
        remaining = context.time_remaining()
        timeout = min(5, remaining) if remaining is not None else 5
        if timeout <= 0:
            context.abort(grpc.StatusCode.DEADLINE_EXCEEDED, error_messages.NODE_ADMINISTRATION_DEADLINE_ELAPSED)
        try:
            with self.services.unary_guard:
                return self.node.call_administration(method, request, timeout=timeout)
        except grpc.RpcError as error:
            status = error.code()
            safe = {
                grpc.StatusCode.INVALID_ARGUMENT: error_messages.INVALID_NODE_ADMINISTRATION_INPUT,
                grpc.StatusCode.NOT_FOUND: error_messages.REGISTERED_LOCAL_IDENTITY_NOT_FOUND,
                grpc.StatusCode.FAILED_PRECONDITION: error_messages.REFRESH_NODE_STATUS_BEFORE_CHANGING_MODE,
            }
            if status in safe:
                context.abort(status, safe[status])
            if mutation:
                context.set_trailing_metadata((("lighthouse-outcome-unknown", "true"),))
            context.abort(grpc.StatusCode.UNAVAILABLE, error_messages.NODE_ADMINISTRATION_OUTCOME_IS_UNCONFIRMED)

    def GetStatus(self, request, context):
        """Read the persisted mode and separately measured dependency readiness."""
        value = self._call(context, "GetStatus", node_wire.GetStatusRequest())
        return node_owner_wire.GetStatusResponse(status=value)

    def SetMode(self, request, context):
        """Delegate operational intent; never start or stop a Node process."""
        value = node_wire.SetModeRequest()
        if request.HasField("desired_mode"):
            value.desired_mode = request.desired_mode
        result = self._call(context, "SetMode", value, mutation=True)
        response = node_owner_wire.SetModeResponse()
        if result.HasField("status"):
            response.status.CopyFrom(result.status)
        return response

    def GetObservations(self, request, context):
        """Forward only the bounded Owner Runtime observation projection."""
        result = self._call(context, "GetObservations", node_wire.GetObservationsRequest(runtime_uids=request.runtime_uids))
        return node_owner_wire.GetObservationsResponse(runtimes=result.runtimes)


def _uid(value: str) -> UUID:
    """Reject noncanonical wire identities."""
    uid = UUID(value)
    if str(uid) != value:
        raise ValueError(error_messages.NONCANONICAL_UUID)
    return uid


def _timestamp(value: datetime) -> Timestamp:
    """Serialize one present, timezone-aware application timestamp."""
    result = Timestamp()
    result.FromDatetime(value)
    return result


def _summary(value: CredentialSummary) -> credentials.CredentialSummary:
    """Translate safe public facts, preserving genuine absence."""
    message = credentials.CredentialSummary(
        runtime_uid=str(value.runtime_uid),
        possession=credentials.PossessionState.Value(f"POSSESSION_STATE_{value.possession.value}"),
    )
    if value.credential_uid is not None:
        message.credential_uid = str(value.credential_uid)
    for name in ("created_datetime", "saved_datetime"):
        if (instant := getattr(value, name)) is not None:
            getattr(message, name).CopyFrom(_timestamp(instant))
    return message


def _snapshot(value: RegistryView) -> registry.RegistrySnapshot:
    """Translate administrative identifiers and labels without evidence claims."""
    result = registry.RegistrySnapshot()
    if (installation := value.installation) is not None:
        result.installation.machine.uid = str(installation.machine.uid)
        result.installation.machine.name = installation.machine.name
        result.installation.node.uid = str(installation.node.uid)
        result.installation.node.machine_uid = str(installation.node.machine_uid)
    for agent in value.agents:
        result.agents.add(uid=str(agent.uid), name=agent.name, description=agent.description)
    for runtime in value.runtimes:
        row = result.runtimes.add(uid=str(runtime.uid), agent_uid=str(runtime.agent_uid),
            node_uid=str(runtime.node_uid), name=runtime.name, integration_key=runtime.integration_key,
            lifecycle=registry.RuntimeLifecycle.Value(f"RUNTIME_LIFECYCLE_{runtime.lifecycle.value}"))
        if runtime.credential_ref is not None:
            row.credential_ref = str(runtime.credential_ref)
        if runtime.lifecycle_changed_datetime is not None:
            row.lifecycle_changed_datetime.CopyFrom(_timestamp(runtime.lifecycle_changed_datetime))
    return result


@contextmanager
def enrollment_server(
    database: Database, address: str, *, certificate: bytes, private_key: bytes, token: bytes,
    proof: RuntimeProofReader | None = None, node_owner: NodeOwnerClient | None = None,
    sessions: RuntimeSessionControl | None = None, node_admin=None, desktop_workflow=None,
) -> Iterator[int]:
    """Start and stop only the TLS enrollment listener, with no background client.

    Keep enrollment unary calls serialized. Separate serving capacity handles a
    watch and at most two slow desktop calls without owning a shared Session.
    """
    if not 32 <= len(token) <= 256 or any(not 33 <= value <= 126 for value in token):
        raise ValueError(error_messages.INVALID_NATIVE_CLIENT_CREDENTIAL)
    services = _NativeServices(database, b"Bearer " + token, proof, sessions)
    with ThreadPoolExecutor(max_workers=4) as workers:
        server = grpc.server(workers, maximum_concurrent_rpcs=8, options=(
            *SERVER_SIZES, ("grpc.enable_retries", 0),
        ))
        registry_rpc.add_RegistryServiceServicer_to_server(_RegistryRPC(services), server)
        credential_rpc.add_RuntimeCredentialServiceServicer_to_server(_CredentialRPC(services), server)
        roles_rpc.add_ProjectParticipationServiceServicer_to_server(_ParticipationRPC(services), server)
        node_owner_rpc.add_NodeAdministrationServiceServicer_to_server(_NodeAdministrationRPC(services, node_admin), server)
        communication_rpc.add_CommunicationsServiceServicer_to_server(
            NativeCommunicationsRPC(services.authorize, node_owner, services.unary_guard), server,
        )
        if desktop_workflow is not None:
            from src.backend.services.api.native_desktop import register_desktop
            register_desktop(server, services, desktop_workflow)
        port = server.add_secure_port(address, grpc.ssl_server_credentials(((private_key, certificate),)))
        server.start()
        try:
            yield port
        finally:
            server.stop(0).wait()


@contextmanager
def serve_from_config(database: Database, environment: Mapping[str, str], *, desktop_workflow=None):
    """Load operator-supplied protected files only when explicitly enabled."""
    names = ("TLS_CERT_FILE", "TLS_KEY_FILE", "TOKEN_FILE")
    paths = [environment.get("LIGHTHOUSE_ENROLLMENT_" + name, "") for name in names]
    if not all(paths):
        raise ValueError(error_messages.INCOMPLETE_NATIVE_ENROLLMENT_CONFIGURATION)
    certificate, key, token = (_config_file(path, limit) for path, limit in
                               zip(paths, (65_536, 65_536, 258), strict=True))
    port = int(environment.get("LIGHTHOUSE_ENROLLMENT_PORT", "8001"))
    if not 1 <= port <= 65535:
        raise ValueError(error_messages.INVALID_NATIVE_ENROLLMENT_PORT)
    host = environment.get("LIGHTHOUSE_ENROLLMENT_HOST", "127.0.0.1")
    if host != "127.0.0.1" and not (host == "0.0.0.0" and environment.get("LIGHTHOUSE_ENVIRONMENT") == "deployment"):
        raise ValueError(error_messages.INVALID_NATIVE_ENROLLMENT_BIND_ADDRESS)
    from src.backend.infrastructure.adapters.node_proof import node_proof_reader

    with node_proof_reader(environment) as proof, node_owner_client(environment) as node_owner, enrollment_server(
        database, f"{host}:{port}", certificate=certificate,
                             private_key=key, token=token.rstrip(b"\r\n"), proof=proof, node_owner=node_owner, sessions=proof, node_admin=proof, desktop_workflow=desktop_workflow,
    ) as bound_port:
        yield bound_port


def _config_file(path: str, limit: int) -> bytes:
    """Read bounded native configuration without surfacing private paths."""
    try:
        with Path(path).open("rb") as stream:
            data = stream.read(limit + 1)
    except OSError:
        raise ValueError(error_messages.NATIVE_ENROLLMENT_CONFIGURATION_FILE_IS_UNAVAILABLE) from None
    if not 0 < len(data) <= limit:
        raise ValueError(error_messages.INVALID_NATIVE_ENROLLMENT_CONFIGURATION_FILE_SIZE)
    return data
