"""Bind individually fenced Owner Runtime actions on native HTTPS only."""

from datetime import UTC, datetime
import json
from typing import Annotated
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from pydantic import Field, ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse

from src.backend.domain.errors.owner_security import OwnerAuthorizationError, OwnerHeldOperationError, OwnerRecoveryRequiredError
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.registry import RegistryConflictError, RegistryNotFoundError
from src.backend.domain.errors.runtime_proof import RuntimeProofError
from src.backend.domain.errors.runtime_presence import RuntimeIntegrationConflictError, RuntimePresenceConflictError
from src.backend.domain.errors.runtime_session import RuntimeSessionConflictError
from src.backend.domain.owner_audit import AuditEventKind, AuditTarget
from src.backend.infrastructure.adapters.machine_leaf import MachineLeafVerifier
from src.backend.infrastructure.database.sqlalchemy.session import Database, RepositoryScope
from src.backend.services.api.owner_api import _fields, write_arguments
from src.backend.services.contracts.owner_control import OwnerControlReader
from src.backend.services.models.runtime_enrollment import EnrollmentTargetInput, PrepareTransition
from src.backend.services.models.runtime_metadata import NetworkRevocationObservation
from src.backend.services.runtime_metadata import RuntimeMetadata
from src.backend.services.models.runtime_sessions import ProtocolModel, SessionProposalView, canonical_v4
from src.backend.services.runtime_enrollment import RuntimeEnrollment
from src.backend.services.runtime_sessions import RuntimeSessions
from src.backend.services.runtime_integration import RuntimeIntegrations
from src.backend.services.models.runtime_integration import BindRuntimeIntegration, RuntimeIntegrationView
from src.backend.services.models.runtime_participation import ChangeParticipation
from src.backend.services.runtime_participation import RuntimeParticipationAdmin

_NO_CACHE = {"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"}
_ACTIONS = {
    "integration": (AuditEventKind.RUNTIME_INTEGRATION_BIND, AuditTarget.RUNTIME_INTEGRATION),
    "participation": (AuditEventKind.RUNTIME_PARTICIPATION_CHANGE, AuditTarget.RUNTIME),
    "issue": (AuditEventKind.ENROLLMENT_ISSUE,AuditTarget.RUNTIME_AUTHORIZATION),
    "register": (AuditEventKind.MACHINE_CERTIFICATE_REGISTER,AuditTarget.MACHINE_CERTIFICATE),
    "activate": (AuditEventKind.MACHINE_CERTIFICATE_ACTIVATE,AuditTarget.MACHINE_CERTIFICATE),
    "revoke": (AuditEventKind.ENROLLMENT_REVOKE,AuditTarget.RUNTIME_AUTHORIZATION),
    "revoke_cert": (AuditEventKind.MACHINE_CERTIFICATE_REVOKE,AuditTarget.MACHINE_CERTIFICATE),
    "confirm_revocation": (AuditEventKind.MACHINE_CERTIFICATE_NETWORK_OBSERVED,AuditTarget.MACHINE_CERTIFICATE),
    "revoke_key": (AuditEventKind.RUNTIME_KEY_REVOKE,AuditTarget.RUNTIME_KEY),
    "replace": (AuditEventKind.RUNTIME_REPLACEMENT_APPROVE,AuditTarget.RUNTIME_OPERATION),
    "prepare_transition": (AuditEventKind.RUNTIME_KEY_TRANSITION,AuditTarget.RUNTIME_TRANSITION),
    "activate_transition": (AuditEventKind.RUNTIME_KEY_TRANSITION,AuditTarget.RUNTIME_TRANSITION),
    "cancel_transition": (AuditEventKind.RUNTIME_KEY_TRANSITION,AuditTarget.RUNTIME_TRANSITION),
}


class CertificateInput(ProtocolModel):
    """Admit bounded public PEM certificate chain text, never private key data."""

    certificate_chain: Annotated[str,Field(strict=True,min_length=1,max_length=32768,repr=False)]


class EmptyBody(ProtocolModel):
    """Require an exact empty object for UID-only steps."""


def _reply(code: str, status: int) -> JSONResponse:
    """Return a sanitized failure with no request or authorization contents."""
    return JSONResponse({"code":code},status_code=status,headers=_NO_CACHE)


class RuntimeOwnerHttp:
    """Separate typed Owner administration from Runtime Machine-authenticated routes."""

    def __init__(self, db: Database, control: OwnerControlReader, machine_ca: bytes) -> None:
        """Validate configured public trust material without any application mutation."""
        self._db, self._control = db, control
        self._leaf = MachineLeafVerifier(machine_ca)

    def _enrollment(self, scope: RepositoryScope) -> RuntimeEnrollment:
        """Compose one request's Machine/Runtime services with shared transactions."""
        return RuntimeEnrollment(scope.runtime_enrollment,scope.runtime_sessions,scope.registry,
                                 scope.owner_security,self._control,scope.owner_audit,scope.transactions)

    def _sessions(self, scope: RepositoryScope) -> RuntimeSessions:
        """Compose the bounded Session authorizer against the inherited Owner fence."""
        return RuntimeSessions(scope.runtime_sessions,scope.registry,scope.owner_security,self._control,
                               scope.owner_sessions,scope.owner_audit,scope.transactions)

    def _parse(self, action: str, uid: UUID, data: object):
        """Validate wire values and public X.509 before opening a database scope."""
        if action == "integration":
            return BindRuntimeIntegration.model_validate(data)
        if action == "participation":
            return ChangeParticipation.model_validate(data)
        if action == "issue":
            command = EnrollmentTargetInput.model_validate(data)
            if command.runtime_uid != uid:
                raise ValueError
            return command
        if action == "prepare_transition":
            command = PrepareTransition.model_validate(data)
            if command.runtime_uid != uid:
                raise ValueError
            return command
        if action == "register":
            encoded = CertificateInput.model_validate(data).certificate_chain.encode("ascii")
            return self._leaf.verify(encoded,now=datetime.now(UTC))
        if action == "replace":
            return SessionProposalView.model_validate(data)
        if action == "confirm_revocation":
            return NetworkRevocationObservation.model_validate(data)
        EmptyBody.model_validate(data)
        return None

    async def _write(self, request: Request, action: str) -> JSONResponse:
        """Use exact request bytes, current Owner Session, CSRF and fresh proof."""
        try:
            owner = getattr(request.app.state,"owner_write_api",None)
            if owner is None:
                raise OwnerAuthorizationError()
            uid = canonical_v4(request.path_params["uid"])
            bearer, operation = await write_arguments(request)
            raw = await request.body()
            wire = json.loads(raw,object_pairs_hook=_fields)
            command = self._parse(action,uid,wire)
            kind,target = _ACTIONS[action]

            def invoke():
                """Run the exact selected operation and receipt in worker-local state."""
                with self._db.open() as scope:
                    fence = owner.admit_write(scope,bearer,operation,kind,target)
                    if action == "integration":
                        service = RuntimeIntegrations(scope.runtime_integrations, scope.registry,
                                                      scope.runtime_sessions, scope.transactions)
                        return service.bind(uid, command, fence).model_dump(mode="json")
                    if action == "participation":
                        service = RuntimeParticipationAdmin(scope.runtime_participation, scope.registry, scope.transactions)
                        return jsonable_encoder(service.change(uid, raw, fence))
                    enrollment = self._enrollment(scope)
                    if action == "issue":
                        return enrollment.issue(command,fence).model_dump(mode="json")
                    if action == "prepare_transition":
                        return enrollment.prepare_transition(command,fence).model_dump(mode="json")
                    if action in ("activate_transition","cancel_transition"):
                        return enrollment.change_transition(uid,activate=action=="activate_transition",
                                                            fence=fence).model_dump(mode="json")
                    if action == "register":
                        return enrollment.register(uid,command,fence).model_dump(mode="json")
                    if action == "activate":
                        return enrollment.activate(uid,fence).model_dump(mode="json")
                    if action == "confirm_revocation":
                        return enrollment.confirm_network_revocation(uid,command,fence).model_dump(mode="json")
                    if action == "revoke":
                        enrollment.revoke(uid,fence)
                    elif action in ("revoke_cert","revoke_key"):
                        enrollment.revoke_public_authority(uid,machine_certificate=action=="revoke_cert",fence=fence)
                    elif action == "replace":
                        self._sessions(scope).approve(uid,command,fence)
                    else:
                        raise RuntimeError("Unsupported Runtime Owner operation")
                    return {"status":"committed"}

            result = await run_in_threadpool(invoke)
            return JSONResponse(result,headers=_NO_CACHE)
        except OwnerAuthorizationError:
            return _reply("owner_authorization_required",401)
        except (RuntimeSessionConflictError, RegistryConflictError, OwnerHeldOperationError,
                RuntimeIntegrationConflictError, RuntimePresenceConflictError):
            return _reply("runtime_owner_operation_held",409)
        except OwnerRecoveryRequiredError:
            return _reply("owner_recovery_required",503)
        except PersistenceError:
            return _reply("runtime_storage_unconfirmed",503)
        except (RuntimeProofError, ValueError, ValidationError, RecursionError):
            return _reply("invalid_runtime_owner_request",422)

    def configure(self, app: FastAPI) -> None:
        """Attach current Runtime admin actions to the native Owner app only."""
        routes = {
            "/api/runtimes/{uid}/integration":"integration",
            "/api/runtimes/{uid}/participation-mode":"participation",
            "/api/runtimes/{uid}/enrollment-authorizations":"issue",
            "/api/machines/{uid}/certificates":"register",
            "/api/machine-certificates/{uid}/activate":"activate",
            "/api/enrollment-authorizations/{uid}/revoke":"revoke",
            "/api/machine-certificates/{uid}/revoke":"revoke_cert",
            "/api/machine-certificates/{uid}/revocation-confirmations":"confirm_revocation",
            "/api/runtime-authentication-keys/{uid}/revoke":"revoke_key",
            "/api/runtime-authentication-operations/{uid}/authorize-replacement":"replace",
            "/api/runtimes/{uid}/key-transitions":"prepare_transition",
            "/api/runtime-key-transitions/{uid}/activate":"activate_transition",
            "/api/runtime-key-transitions/{uid}/cancel":"cancel_transition",
        }

        def handler(action: str):
            """Return one typed action handler without exposing a route-name argument."""
            async def route(request: Request) -> JSONResponse:
                """Dispatch this reviewed administrative action."""
                return await self._write(request,action)
            return route

        reads = {
            "/api/runtimes/{uid}/integration":"integration",
            "/api/runtimes/{uid}/integration-history":"integration_history",
            "/api/runtime-integration-operations/{uid}":"integration_receipt",
            "/api/runtimes/{uid}/presence":"presence",
            "/api/runtimes/{uid}/observations":"observations",
            "/api/runtimes/{uid}/participation-mode":"participation",
            "/api/runtimes/{uid}/authentication":"authentication",
            "/api/machines/{uid}/certificates":"certificates",
            "/api/machine-certificates/{uid}":"certificate",
            "/api/runtime-authentication-operations/{uid}":"operation",
            "/api/runtime-key-transitions/{uid}":"transition",
        }
        for path,reader in reads.items():
            app.add_api_route(path,self._read_handler(reader),methods=["GET"],name="runtime_owner_"+reader)
        for path,action in routes.items():
            app.add_api_route(path,handler(action),methods=["POST"],name="runtime_owner_"+action)

    def _read_handler(self, reader: str):
        """Bind one synchronous worker-local public read before exposing the path."""
        def handler(request: Request) -> JSONResponse:
            """Read only the registered resource without renewing Owner authority."""
            return self._read(request,reader)
        return handler

    def _read(self, request: Request, reader: str) -> JSONResponse:
        """Retrieve nonsecret metadata through an exact current Owner read."""
        try:
            owner = getattr(request.app.state,"owner_write_api",None)
            if owner is None:
                raise OwnerAuthorizationError()
            if request.scope.get("raw_path") != request.url.path.encode("utf-8"):
                raise ValueError()
            cursor = None
            query = tuple(request.query_params.multi_items())
            if query:
                if reader not in ("integration_history", "observations") or len(query) != 1 or query[0][0] != "before":
                    raise ValueError()
                cursor = canonical_v4(query[0][1])
                if request.scope["query_string"] != b"before=" + str(cursor).encode("ascii"):
                    raise ValueError()
            uid = canonical_v4(request.path_params["uid"])
            with self._db.open() as scope:
                fence = owner.session_fence(scope,request)
                if reader == "integration_receipt":
                    context = fence.prepare_final()
                    with scope.transactions.transaction(read_only=True):
                        fence.authority.require_in_scope(context, fence.digest, lock=False)
                        value = scope.runtime_integrations.receipt(uid)
                        if value is None:
                            raise RegistryNotFoundError()
                        value = RuntimeIntegrationView.from_native(value).model_dump(mode="json")
                elif reader in ("participation", "integration", "integration_history", "presence", "observations"):
                    context = fence.prepare_final()
                    with scope.transactions.transaction(read_only=True):
                        fence.authority.require_in_scope(context, fence.digest, lock=False)
                        if scope.registry.runtime(uid) is None:
                            raise RegistryNotFoundError()
                        if reader == "presence":
                            value = scope.runtime_metadata.presence(uid, context.authority_epoch, scope.owner_sessions.now()) | {"runtime_uid":uid}
                        elif reader == "observations":
                            value = scope.runtime_observations.history(uid, scope.owner_sessions.now(), cursor)
                        elif reader == "integration_history":
                            value = scope.runtime_integrations.history(uid, cursor)
                        elif reader == "participation":
                            value = scope.runtime_participation.read(uid)
                        else:
                            value = scope.runtime_integrations.current(uid, lock=False)
                        if value is None and cursor is not None:
                            raise RegistryNotFoundError()
                elif reader == "transition":
                    value = self._enrollment(scope).read_transition(uid,fence)
                else:
                    metadata = RuntimeMetadata(scope.runtime_metadata,scope.runtime_enrollment,
                                               scope.registry,scope.transactions)
                    value = getattr(metadata,reader)(uid,fence)
            return JSONResponse(jsonable_encoder(value),headers=_NO_CACHE)
        except OwnerAuthorizationError:
            return _reply("owner_authorization_required",401)
        except RegistryNotFoundError:
            return _reply("runtime_metadata_not_found",404)
        except OwnerRecoveryRequiredError:
            return _reply("owner_recovery_required",503)
        except PersistenceError:
            return _reply("runtime_storage_unconfirmed",503)
        except (ValueError, ValidationError):
            return _reply("invalid_runtime_owner_request",422)
