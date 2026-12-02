"""Expose the Registry only through the existing native Owner boundary."""

import json

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from src.backend.domain.errors.owner_security import OwnerAuthorizationError, OwnerHeldOperationError, OwnerRecoveryRequiredError
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.registry import RegistryConflictError, RegistryNotFoundError
from src.backend.domain.owner_audit import AuditEventKind, AuditTarget
from src.backend.domain.registry_lifecycle import LifecycleAction
from src.backend.services.api.owner_api import _fields, write_arguments
from src.backend.services.models.registry import (
    AgentView, AssociateMachine, AssociationView, CloseAssociation, LifecycleRequest,
    MachineAssociationView, MachineView, RegisterIdentity, RegisterMachine, RuntimeView, canonical_uid,
)
from src.backend.services.registry_service import RegistryService

_READ = (
    ("/api/agents", AgentView, "agents", True),
    ("/api/agents/{uid}", AgentView, "agent", False),
    ("/api/agents/{uid}/runtimes", RuntimeView, "runtimes", True),
    ("/api/runtimes/{uid}", RuntimeView, "runtime", False),
    ("/api/runtimes/{uid}/machine-associations", AssociationView, "history", True),
    ("/api/machines", MachineView, "machines", True),
    ("/api/machines/{uid}", MachineView, "machine", False),
    ("/api/machines/{uid}/machine-associations", MachineAssociationView, "machine_history", True),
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


def _error(error):
    for kind, (status, code) in _ERRORS.items():
        if isinstance(error, kind):
            return JSONResponse({"code": code}, status_code=status, headers=_CACHE)
    raise error


def _request_uid(request):
    value = request.path_params.get("uid")
    return canonical_uid(value) if value is not None else None


def _read_endpoint(database, model, reader, many):
    def read(request: Request):
        try:
            api = getattr(request.app.state, "owner_write_api", None)
            if api is None:
                raise OwnerAuthorizationError()
            path = request.url.path
            if request.scope.get("query_string") or request.scope.get("raw_path") != path.encode("utf-8"):
                raise ValueError()
            uid = _request_uid(request)
            with database.open() as scope:
                service = RegistryService(scope.registry, scope.owner_audit, scope.transactions)
                value = service.read(reader, uid, api.session_fence(scope, request))
            def encode(row):
                if reader == "machine_history":
                    row = {"association": row[0], "runtime": row[1]}
                return model.model_validate(row).model_dump(mode="json")
            return JSONResponse([encode(row) for row in value] if many else encode(value), headers=_CACHE)
        except tuple(_ERRORS) as error:
            return _error(error)
    return read


def _write_endpoint(database, input_model, output_model, kind, target, command):
    async def write(request: Request):
        try:
            api = getattr(request.app.state, "owner_write_api", None)
            if api is None:
                raise OwnerAuthorizationError()
            bearer, operation = await write_arguments(request)
            uid = _request_uid(request)
            data = input_model.model_validate(json.loads(await request.body(), object_pairs_hook=_fields))
            event = kind(data) if callable(kind) else kind

            def invoke():
                with database.open() as scope:
                    fence = api.admit_write(scope, bearer, operation, event, target)
                    service = RegistryService(scope.registry, scope.owner_audit, scope.transactions)
                    return command(service, uid, data, fence)

            result = await run_in_threadpool(invoke)
            return JSONResponse(output_model.model_validate(result).model_dump(mode="json"), headers=_CACHE)
        except (ValidationError, *tuple(_ERRORS)) as error:
            return _error(error)
    return write


def configure_registry(app: FastAPI, database) -> None:
    """Bind each explicitly supported route to one typed operation."""
    for path, model, reader, many in _READ:
        app.add_api_route(path, _read_endpoint(database, model, reader, many), methods=["GET"],
                          name="registry_" + reader)

    def add(path, input_model, output_model, kind, target, command):
        app.add_api_route(path, _write_endpoint(database, input_model, output_model, kind, target, command),
                          methods=["POST"], name="registry_" + path)

    add("/api/agents", RegisterIdentity, AgentView, AuditEventKind.AGENT_REGISTER, AuditTarget.AGENT,
        lambda s, _, d, f: s.register_agent(d.name, d.description, f))
    add("/api/agents/{uid}/runtimes", RegisterIdentity, RuntimeView,
        AuditEventKind.RUNTIME_REGISTER, AuditTarget.RUNTIME,
        lambda s, u, d, f: s.register_runtime(u, d.name, d.description, f))
    add("/api/machines", RegisterMachine, MachineView, AuditEventKind.MACHINE_REGISTER, AuditTarget.MACHINE,
        lambda s, _, d, f: s.register_machine(d.name, d.description, d.operating_system, f))
    for group, target, model, apply in (
        ("agents", AuditTarget.AGENT, AgentView, RegistryService.change_agent),
        ("runtimes", AuditTarget.RUNTIME, RuntimeView, RegistryService.change_runtime),
        ("machines", AuditTarget.MACHINE, MachineView, RegistryService.change_machine),
    ):
        for action in LifecycleAction:
            event = AuditEventKind(f"{target.value}_{action.value}")
            add(f"/api/{group}/{{uid}}/{action.value}", LifecycleRequest, model, event, target,
                lambda s, u, _, f, a=action, call=apply: call(s, u, a, f))
    add("/api/runtimes/{uid}/machine-associations", AssociateMachine, AssociationView,
        lambda data: AuditEventKind.ASSOCIATION_CREATE if data.expected_uid is None
        else AuditEventKind.ASSOCIATION_REASSIGN, AuditTarget.ASSOCIATION,
        lambda s, u, d, f: s.change_association(u, d.machine_uid, d.expected_uid, f))
    add("/api/runtimes/{uid}/machine-associations/close", CloseAssociation, AssociationView,
        AuditEventKind.ASSOCIATION_CLOSE, AuditTarget.ASSOCIATION,
        lambda s, u, d, f: s.change_association(u, None, d.expected_uid, f))
