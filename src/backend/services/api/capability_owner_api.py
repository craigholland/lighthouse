"""Expose exact native Owner capability publication and public receipt."""

import json
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from src.backend.domain.errors.owner_security import (
    OwnerAuthorizationError, OwnerHeldOperationError, OwnerRecoveryRequiredError,
)
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.runtime_presence import RuntimePresenceConflictError
from src.backend.domain.owner_audit import AuditEventKind, AuditTarget
from src.backend.domain.runtime_capability_manifest import CapabilityPublication, ManifestSubject
from src.backend.services.api.owner_api import _fields, write_arguments
from src.backend.services.models.runtime_capabilities import CapabilityPublicationInput
from src.backend.services.models.runtime_sessions import canonical_v4
from src.backend.services.runtime_capabilities import CapabilityManifestAdmin

_NO_CACHE = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


def _response(value: CapabilityPublication) -> JSONResponse:
    """Return the bounded public revision receipt; never serialize a bare digest."""
    return JSONResponse({
        "manifest_uid": str(value.manifest_uid), "revision_uid": str(value.revision_uid),
        "ordinal": value.ordinal, "document_digest": value.document_digest.hex(),
        "owner_uid": str(value.owner_uid), "operation_uid": str(value.operation_uid),
        "epoch": value.epoch, "recorded_at": value.recorded_at.isoformat(),
    }, headers=_NO_CACHE)


def _denial(status: int, code: str) -> JSONResponse:
    """Suppress invalid caller bytes, secrets and internals from failures."""
    return JSONResponse({"code": code}, status_code=status, headers=_NO_CACHE)


def configure_capability_owner(app: FastAPI) -> None:
    """Bind only exact Agent/Runtime publication routes, not the Runtime listener."""
    def publish(subject: ManifestSubject):
        """Pin the subject from the installed route, not caller JSON."""
        async def route(request: Request) -> JSONResponse:
            """Validate before admitting a protected fresh Owner operation."""
            try:
                owner = request.app.state.owner_write_api
                uid = canonical_v4(request.path_params["uid"])
                bearer, operation = await write_arguments(request)
                raw = await request.body()
                command = CapabilityPublicationInput.model_validate(json.loads(raw.decode("utf-8"), object_pairs_hook=_fields))

                def invoke() -> CapabilityPublication:
                    """Use the worker-local scope and inherited fresh Owner audit fence."""
                    with request.app.state.database.open() as scope:
                        fence = owner.admit_write(scope, bearer, operation, AuditEventKind.CAPABILITY_MANIFEST_PUBLISH,
                                                  AuditTarget.CAPABILITY_REVISION)
                        return CapabilityManifestAdmin(scope.runtime_capabilities, scope.registry, scope.transactions).publish(
                            subject, uid, raw, command, fence,
                        )

                return _response(await run_in_threadpool(invoke))
            except OwnerAuthorizationError:
                return _denial(401, "owner_authorization_required")
            except (RuntimePresenceConflictError, OwnerHeldOperationError):
                return _denial(409, "capability_publication_held")
            except OwnerRecoveryRequiredError:
                return _denial(503, "owner_recovery_required")
            except PersistenceError:
                return _denial(503, "capability_storage_unconfirmed")
            except (ValueError, ValidationError, RecursionError):
                return _denial(422, "invalid_capability_publication")
        return route

    def receipt(request: Request) -> JSONResponse:
        """Reconcile a committed publication by UID without another approval or write."""
        try:
            if (request.scope.get("query_string")
                    or request.scope.get("raw_path") != request.url.path.encode("utf-8")):
                raise ValueError()
            uid = canonical_v4(request.path_params["uid"])
            with request.app.state.database.open() as scope:
                fence = request.app.state.owner_write_api.session_fence(scope, request)
                context = fence.prepare_final()
                with scope.transactions.transaction(read_only=True):
                    fence.authority.require_in_scope(context, fence.digest, lock=False)
                    value = scope.runtime_capabilities.receipt(uid)
            return _denial(404, "capability_publication_not_found") if value is None else _response(value)
        except OwnerAuthorizationError:
            return _denial(401, "owner_authorization_required")
        except OwnerRecoveryRequiredError:
            return _denial(503, "owner_recovery_required")
        except PersistenceError:
            return _denial(503, "capability_storage_unconfirmed")
        except ValueError:
            return _denial(422, "invalid_capability_operation")

    app.add_api_route("/api/capability-manifest-operations/{uid}", receipt, methods=["GET"],
                      name="owner_capability_manifest_receipt")
    app.add_api_route("/api/agents/{uid}/capability-manifest", publish(ManifestSubject.AGENT),
                      methods=["POST"], name="owner_publish_agent_capabilities")
    app.add_api_route("/api/runtimes/{uid}/capability-manifest", publish(ManifestSubject.RUNTIME),
                      methods=["POST"], name="owner_publish_runtime_capabilities")
