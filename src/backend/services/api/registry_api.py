"""Expose the Registry only through the existing native Owner boundary."""

import json
from collections.abc import Awaitable, Callable
from typing import TypeVar
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from src.backend.domain.errors.owner_security import OwnerAuthorizationError, OwnerHeldOperationError, OwnerRecoveryRequiredError
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.registry import RegistryConflictError, RegistryNotFoundError
from src.backend.domain.owner_audit import AuditEventKind, AuditTarget
from src.backend.domain.registry_lifecycle import LifecycleAction
from src.backend.infrastructure.database.sqlalchemy.session import Database
from src.backend.services.api.owner_api import _fields, write_arguments
from src.backend.services.models.registry import (
    AssociateMachine, CloseAssociation, LifecycleChange, LifecycleRequest,
    RegisterIdentity, RegisterMachine, RegisterRuntime, RegistryModel, RegistryRead,
    RegistryResource, RegistryTarget, canonical_uid,
)
from src.backend.services.owner_write_fence import OwnerWriteFence
from src.backend.services.registry_service import RegistryService

Input = TypeVar("Input", bound=RegistryModel)
_READ: tuple[tuple[str, RegistryResource], ...] = (
    ("/api/agents", "agents"),
    ("/api/agents/{uid}", "agent"),
    ("/api/agents/{uid}/runtimes", "runtimes"),
    ("/api/runtimes/{uid}", "runtime"),
    ("/api/runtimes/{uid}/machine-associations", "history"),
    ("/api/machines", "machines"),
    ("/api/machines/{uid}", "machine"),
    ("/api/machines/{uid}/machine-associations", "machine_history"),
)
_CACHE = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
_ERRORS = {
    OwnerAuthorizationError: (401, "owner_authorization_required"),
    OwnerHeldOperationError: (409, "owner_operation_held"),
    OwnerRecoveryRequiredError: (503, "owner_recovery_required"),
    PersistenceError: (503, "registry_storage_unconfirmed"),
    RegistryConflictError: (409, "registry_state_changed"),
    RegistryNotFoundError: (404, "registry_not_found"),
    ValueError: (422, "invalid_registry_request"),
}


def _error(error: Exception) -> JSONResponse:
    """Return a sanitized response for known errors; propagate unexpected failures."""
    for kind, (status, code) in _ERRORS.items():
        if isinstance(error, kind):
            return JSONResponse({"code": code}, status_code=status, headers=_CACHE)
    raise error


def _request_uid(request: Request) -> UUID | None:
    """Decode the optional path UID, rejecting aliases before admission."""
    value = request.path_params.get("uid")
    return canonical_uid(value) if value is not None else None


def _read_endpoint(database: Database, reader: RegistryResource) -> Callable[[Request], JSONResponse]:
    """Bind one finite read selector to a synchronous worker-local handler."""

    def read(request: Request) -> JSONResponse:
        """Authorize one exact path and serialize the already validated service result."""
        try:
            api = getattr(request.app.state, "owner_write_api", None)
            if api is None:
                raise OwnerAuthorizationError()
            path = request.url.path
            if request.scope.get("query_string") or request.scope.get("raw_path") != path.encode("utf-8"):
                raise ValueError()
            query = RegistryRead(resource=reader, uid=_request_uid(request))
            with database.open() as scope:
                service = RegistryService(scope.registry, scope.owner_audit, scope.transactions)
                value = service.read(query, api.session_fence(scope, request))
            payload = ([row.model_dump(mode="json") for row in value] if isinstance(value, tuple)
                       else value.model_dump(mode="json"))
            return JSONResponse(payload, headers=_CACHE)
        except tuple(_ERRORS) as error:
            return _error(error)
    return read


def _write_endpoint(
    database: Database, input_model: type[Input],
    kind: AuditEventKind | Callable[[Input], AuditEventKind], target: AuditTarget,
    command: Callable[[RegistryService, UUID | None, Input, OwnerWriteFence], RegistryModel],
) -> Callable[[Request], Awaitable[JSONResponse]]:
    """Bind the body schema and audit target without moving policy into HTTP."""

    async def write(request: Request) -> JSONResponse:
        """Parse the exact bounded body before admission; run final work in one worker."""
        try:
            api = getattr(request.app.state, "owner_write_api", None)
            if api is None:
                raise OwnerAuthorizationError()
            bearer, operation = await write_arguments(request)
            uid = _request_uid(request)
            data = input_model.model_validate(json.loads(await request.body(), object_pairs_hook=_fields))
            event = kind(data) if callable(kind) else kind

            def invoke() -> RegistryModel:
                """Admit the signed operation and invoke the service in the same worker."""
                with database.open() as scope:
                    fence = api.admit_write(scope, bearer, operation, event, target)
                    service = RegistryService(scope.registry, scope.owner_audit, scope.transactions)
                    return command(service, uid, data, fence)

            result = await run_in_threadpool(invoke)
            return JSONResponse(result.model_dump(mode="json"), headers=_CACHE)
        except (ValidationError, *tuple(_ERRORS)) as error:
            return _error(error)
    return write


def configure_registry(app: FastAPI, database: Database) -> None:
    """Bind each explicitly supported route to one typed operation."""
    for path, reader in _READ:
        app.add_api_route(path, _read_endpoint(database, reader), methods=["GET"],
                          name="registry_" + reader)

    def add(
        path: str, input_model: type[Input],
        kind: AuditEventKind | Callable[[Input], AuditEventKind], target: AuditTarget,
        command: Callable[[RegistryService, UUID | None, Input, OwnerWriteFence], RegistryModel],
    ) -> None:
        """Install one POST route behind the inherited Owner and CSRF guards."""
        app.add_api_route(path, _write_endpoint(database, input_model, kind, target, command),
                          methods=["POST"], name="registry_" + path)

    add("/api/agents", RegisterIdentity, AuditEventKind.AGENT_REGISTER, AuditTarget.AGENT,
        lambda s, _, d, f: s.register_agent(d, f))
    add("/api/agents/{uid}/runtimes", RegisterIdentity,
        AuditEventKind.RUNTIME_REGISTER, AuditTarget.RUNTIME,
        lambda s, u, d, f: s.register_runtime(RegisterRuntime(agent_uid=u, name=d.name, description=d.description), f))
    add("/api/machines", RegisterMachine, AuditEventKind.MACHINE_REGISTER, AuditTarget.MACHINE,
        lambda s, _, d, f: s.register_machine(d, f))
    for group, target, apply in (
        ("agents", AuditTarget.AGENT, RegistryService.change_agent),
        ("runtimes", AuditTarget.RUNTIME, RegistryService.change_runtime),
        ("machines", AuditTarget.MACHINE, RegistryService.change_machine),
    ):
        for action in LifecycleAction:
            event = AuditEventKind(f"{target.value}_{action.value}")
            add(f"/api/{group}/{{uid}}/{action.value}", LifecycleRequest, event, target,
                lambda s, u, _, f, a=action, call=apply: call(s, LifecycleChange(uid=u, action=a), f))
    add("/api/runtimes/{uid}/machine-associations", AssociateMachine,
        lambda data: AuditEventKind.ASSOCIATION_CREATE if data.expected_uid is None
        else AuditEventKind.ASSOCIATION_REASSIGN, AuditTarget.ASSOCIATION,
        lambda s, u, d, f: s.change_association(RegistryTarget(uid=u), d, f))
    add("/api/runtimes/{uid}/machine-associations/close", CloseAssociation,
        AuditEventKind.ASSOCIATION_CLOSE, AuditTarget.ASSOCIATION,
        lambda s, u, d, f: s.change_association(RegistryTarget(uid=u), d, f))
