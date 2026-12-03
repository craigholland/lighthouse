"""Fail-closed HTTPS production boundary for the native Owner session."""

import base64
import binascii
import json
import re
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from src.backend.domain.errors.owner_security import (
    OwnerAuthorizationError, OwnerHeldOperationError, OwnerRecoveryRequiredError,
)
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.owner_audit import AuditEventKind, AuditTarget
from src.backend.domain.owner_grant import OwnerOperation
from src.backend.domain.owner_operator import OperatorReceipt
from src.backend.infrastructure.adapters.runtime_trust_inventory import ProtectedRuntimeTrustFile
from src.backend.services.runtime_trust_recovery import RuntimeTrustRecovery
from src.backend.services.models.runtime_trust_inventory import inventory_bytes
from src.backend.domain.owner_security import ReadyOwnerControl, SecurityMode
from src.backend.infrastructure.adapters.owner_control import ProtectedOwnerControlFile
from src.backend.infrastructure.adapters.owner_webauthn import OwnerWebAuthn
from src.backend.services.api.registry_routes import registry_write
from src.backend.services.api.runtime_owner_routes import owner_body_limit, runtime_owner_write
from src.backend.services.owner_admission import require_ready_installation
from src.backend.services.owner_enrollment import OwnerEnrollment
from src.backend.services.owner_fresh_verification import OwnerFreshVerification
from src.backend.services.owner_login import OwnerLogin
from src.backend.services.owner_operator import OwnerOperator
from src.backend.services.owner_restore_fence import OwnerRestoreFence
from src.backend.services.owner_session_authority import OwnerSessionAuthority, digest_owner_bearer
from src.backend.services.owner_write_fence import OwnerSessionFence, OwnerWriteFence

_OPERATOR = {
    "/api/owner/operator/begin": ("begin", {"operation_uid", "mode"}),
    "/api/owner/operator/register": ("register", {"operation_uid", "credential"}),
    "/api/owner/operator/finish": ("finish", {"operation_uid", "credential", "recovery_code_uid"}),
    "/api/owner/operator/restore-prepare": ("restore_prepare", {"operation_uid"}),
    "/api/owner/operator/restore-status": ("restore_status", {"operation_uid"}),
    "/api/owner/operator/runtime-trust-inventory": ("runtime_trust", {"operation_uid","source"}),
    "/api/owner/operator/abandon": ("abandon", {"operation_uid"}),
    "/api/owner/operator/receipt": ("receipt", {"operation_uid"}),
}
_RECOVERY_STATUS = "/api/owner/recovery/status"
_HEALTH = frozenset({"/health/live", "/health/ready"})
_OWNER_ROUTES = frozenset({
    ("POST", "/api/owner/session/begin"), ("POST", "/api/owner/session/finish"),
    ("GET", "/api/owner/session"), ("POST", "/api/owner/session/keepalive"),
    ("POST", "/api/owner/session/logout"), ("POST", "/api/owner/fresh/begin"),
    ("POST", "/api/owner/fresh/finish"),
})
_LIMIT = 32_768
_CACHE = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


def _deny(status: int, detail: str) -> JSONResponse:
    """Return a stable bounded response without inputs or exception details."""
    return JSONResponse({"detail": detail}, status_code=status, headers=_CACHE)


def _bearer(request: Request) -> str:
    """Require a single explicit bearer, never cookies or browser identity."""
    values = request.headers.getlist("authorization")
    if len(values) != 1 or not values[0].startswith("Bearer "):
        raise OwnerAuthorizationError()
    return values[0][7:]


def _decode(value: object, maximum: int) -> bytes:
    """Decode bounded canonical base64url fields without permissive normalization."""
    if not isinstance(value, str) or len(value) > 2 * maximum or not value.isascii():
        raise OwnerAuthorizationError()
    data = value.encode()
    try:
        decoded = base64.b64decode(data + b"=" * (-len(data) % 4), altchars=b"-_", validate=True)
    except (ValueError, binascii.Error):
        raise OwnerAuthorizationError() from None
    if len(decoded) > maximum or base64.urlsafe_b64encode(decoded).rstrip(b"=") != data:
        raise OwnerAuthorizationError()
    return decoded


def _fields(pairs):
    """Reject duplicate protocol fields, including nested JSON credentials."""
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise ValueError("Duplicate protocol field")
        fields[key] = value
    return fields


async def _body(request: Request, keys: set[str]) -> dict:
    """Require one bounded JSON object with the exact expected field set."""
    types = request.headers.getlist("content-type")
    if len(types) != 1 or types[0].split(";", 1)[0].strip().lower() != "application/json":
        raise OwnerAuthorizationError()
    chunks = bytearray()
    async for part in request.stream():
        if len(chunks) + len(part) > _LIMIT:
            raise OwnerAuthorizationError()
        chunks.extend(part)
    try:
        value = json.loads(chunks.decode("utf-8"), object_pairs_hook=_fields)
    except (ValueError, RecursionError):
        raise OwnerAuthorizationError() from None
    if not isinstance(value, dict) or value.keys() != keys:
        raise OwnerAuthorizationError()
    return value


def _operator_proof(request: Request) -> bytes:
    """Accept only the distinct operator scheme and exact canonical 256-bit capability."""
    values = request.headers.getlist("authorization")
    prefix = "Lighthouse-Operator "
    if len(values) != 1 or not values[0].startswith(prefix):
        raise OwnerAuthorizationError()
    proof = _decode(values[0][len(prefix):], 32)
    if len(proof) != 32:
        raise OwnerAuthorizationError()
    return proof


def _operator_uid(value: object) -> UUID:
    """Require a canonical nonzero identifier; do not normalize caller inputs."""
    if not isinstance(value, str):
        raise OwnerAuthorizationError()
    result = UUID(value)
    if str(result) != value or result.int == 0:
        raise OwnerAuthorizationError()
    return result


def _operator_receipt(receipt: OperatorReceipt) -> dict:
    """Give the private operator typed evidence without bearer or paper verifier."""
    binding = receipt.binding
    return {"status": "committed", "operation_uid": str(binding.operation_uid),
            "installation_uid": str(binding.installation_uid), "owner_uid": str(binding.owner_uid),
            "mode": binding.mode.value, "prior_epoch": binding.prior_epoch, "next_epoch": binding.next_epoch,
            "database": {"system_identifier": str(binding.database.system_identifier),
                         "database_oid": binding.database.database_oid},
            "recovery_code_uid": str(receipt.recovery_code_uid), "committed_at": receipt.committed_at.isoformat(),
            **({"runtime_inventory_digest":receipt.runtime_inventory_digest} if receipt.runtime_inventory_digest else {})}


def _operation(data: dict) -> OwnerOperation:
    """Reconstruct the commitment, not the request body, from the native envelope."""
    if not isinstance(data["method"], str) or not isinstance(data["path"], str):
        raise OwnerAuthorizationError()
    return OwnerOperation(
        UUID(data["operation_uid"]), data["method"], data["path"], _decode(data["body_digest"], 32),
    )


def is_fenced_write(path: str) -> bool:
    """Admit only the individually integrated administrative write routes."""
    return registry_write(path) or runtime_owner_write(path) or path in {"/api/projects", "/api/github/authorizations"} or re.fullmatch(
        r"/api/github/authorizations/[^/]{1,128}/registration", path,
    ) is not None


def is_session_workflow(path: str) -> bool:
    """Allow only existing authenticated steps with their own side-effect controls."""
    return re.fullmatch(
        r"/api/(?:github/authorizations/[^/]{1,128}/(?:poll|cancel|candidates/refresh)"
        r"|repo-accounts/[0-9a-f-]{36}/(?:repositories|authorization/check))", path,
    ) is not None


async def write_arguments(request: Request) -> tuple[str, OwnerOperation]:
    """Read the bounded raw body buffered by the existing CSRF boundary."""
    values = request.headers.getlist("x-lighthouse-operation")
    try:
        uid = UUID(values[0]) if len(values) == 1 else None
    except ValueError:
        raise OwnerAuthorizationError() from None
    raw_path = request.scope.get("raw_path", b"")
    path = request.url.path
    if (
        uid is None or uid.int == 0 or str(uid) != values[0]
        or request.scope.get("query_string") or raw_path != path.encode("utf-8")
        or request.method != "POST" or not is_fenced_write(path)
    ):
        raise OwnerAuthorizationError()
    body = await request.body()
    if len(body) > owner_body_limit(path):
        raise OwnerAuthorizationError()
    return _bearer(request), OwnerOperation.from_request(uid, request.method, path, body)


class OwnerApi:
    """Compose request-local services for the native loopback transport."""

    def __init__(self, database, control_path: Path) -> None:
        """Bind an explicit protected configuration path without opening it."""
        self._database = database
        self._control = ProtectedOwnerControlFile(control_path)
        self._restore_intent = ProtectedOwnerControlFile(control_path.with_name("restore-intent.json"))
        self._runtime_restore = ProtectedRuntimeTrustFile(control_path.with_name("runtime-trust-restore.json"))
        self._runtime_recovery = ProtectedRuntimeTrustFile(control_path.with_name("runtime-trust-recovery.json"))
        self._verifier = OwnerWebAuthn()

    def invoke_operator(self, action: str, proof: bytes, arguments: dict) -> dict:
        """Expose only the fixed enrollment and restore stages to the private transport."""
        uid = _operator_uid(arguments["operation_uid"])
        mode = None
        credential = None
        if action == "begin":
            mode = SecurityMode(arguments["mode"])
            if mode not in {SecurityMode.BOOTSTRAP_PENDING, SecurityMode.RECOVERY_PENDING}:
                raise OwnerAuthorizationError()
        if action in {"register", "finish"}:
            if not isinstance(arguments["credential"], dict):
                raise OwnerAuthorizationError()
            credential = json.dumps(arguments["credential"], separators=(",", ":")).encode()
        with self._database.open() as scope:
            if action == "runtime_trust":
                if arguments["source"] == "restore":
                    inventory = OwnerRestoreFence(
                        self._control,self._restore_intent,scope.owner_security,scope.owner_sessions,
                        scope.owner_audit,scope.transactions,
                    ).trust_inventory(uid,proof,trust=scope.runtime_trust,registry=scope.registry)
                elif arguments["source"] == "recovery":
                    inventory = OwnerOperator(
                        self._control,scope.owner_security,scope.owner_operator,scope.owner_sessions,
                        scope.owner_audit,scope.transactions,
                    ).trust_inventory(uid,proof,trust=scope.runtime_trust,registry=scope.registry)
                else:
                    raise OwnerAuthorizationError()
                return json.loads(inventory_bytes(inventory))
            if action in {"restore_prepare", "restore_status"}:
                fence = OwnerRestoreFence(
                    self._control, self._restore_intent, scope.owner_security,
                    scope.owner_sessions, scope.owner_audit, scope.transactions,
                )
                guard = fence.prepare(uid, proof) if action == "restore_prepare" else fence.receipt(uid, proof)
                return {"status": "recovery_required", "operation_uid": str(uid),
                        "installation_uid": str(guard.installation_uid), "owner_uid": str(guard.owner_uid),
                        "authority_epoch": guard.authority_epoch,
                        "database": {"system_identifier": str(guard.database.system_identifier),
                                     "database_oid": guard.database.database_oid}}
            if action == "abandon":
                retired = OwnerOperator(
                    self._control, scope.owner_security, scope.owner_operator, scope.owner_sessions,
                    scope.owner_audit, scope.transactions,
                ).abandon_expired(uid, proof)
                return {"status": "abandoned", "operation_uid": str(uid),
                        "installation_uid": str(retired.installation_uid), "owner_uid": str(retired.owner_uid),
                        "authority_epoch": retired.prior_epoch,
                        "database": {"system_identifier": str(retired.database.system_identifier),
                                     "database_oid": retired.database.database_oid}}
            service = OwnerEnrollment(
                self._control, scope.owner_security, scope.owner_operator, scope.owner_sessions,
                scope.owner_audit, scope.transactions, scope.owner_ceremonies, self._verifier,
                runtime_recovery=RuntimeTrustRecovery(scope.runtime_trust,scope.registry,
                                                       self._runtime_recovery,self._runtime_restore),
            )
            if action == "begin":
                return {"options": json.loads(service.begin(uid, proof, mode=mode))}
            if action == "register":
                return {"options": json.loads(service.register(uid, proof, credential))}
            if action == "finish":
                return _operator_receipt(service.finish(
                    uid, proof, credential, _operator_uid(arguments["recovery_code_uid"]),
                ))
            if action == "receipt":
                return _operator_receipt(service.receipt(uid, proof))
            raise OwnerAuthorizationError()

    def public_status(self) -> str:
        """Expose no installation identity, secret, timestamp, or failure detail."""
        try:
            state = self._control.read_protected()
            if state.mode not in {SecurityMode.READY, SecurityMode.BOOTSTRAP_PENDING}:
                return "recovery_required"
            with self._database.open() as scope, scope.transactions.transaction(read_only=True):
                guard = scope.owner_security.read()
                if state.mode is SecurityMode.BOOTSTRAP_PENDING:
                    expected = scope.owner_security.current_database() == state.database
                    matches = guard is not None and (
                        guard.mode is SecurityMode.BOOTSTRAP_PENDING
                        and guard.installation_uid == state.installation_uid
                        and guard.owner_uid == state.owner_uid
                        and guard.authority_epoch == state.authority_epoch
                    )
                    return "setup_required" if expected and (guard is None or matches) else "recovery_required"
                require_ready_installation(ReadyOwnerControl(
                    state.installation_uid, state.owner_uid, state.authority_epoch, state.database,
                ), guard)
                return "locked"
        except (OwnerRecoveryRequiredError, PersistenceError, OSError):
            return "recovery_required"

    def session_fence(self, scope, request: Request) -> OwnerSessionFence:
        """Construct a request-local guard for an implicit credential update."""
        return OwnerSessionFence(OwnerSessionAuthority(
            self._control, scope.owner_security, scope.owner_sessions, scope.owner_audit,
            scope.transactions,
        ), digest_owner_bearer(_bearer(request)))

    def admit_write(
        self, scope, bearer: str, operation: OwnerOperation,
        kind: AuditEventKind, target: AuditTarget,
    ) -> OwnerWriteFence:
        """Claim fresh authority in the same worker graph used by the later write."""
        authority = OwnerSessionAuthority(
            self._control, scope.owner_security, scope.owner_sessions, scope.owner_audit,
            scope.transactions,
        )
        grants = OwnerFreshVerification(
            authority, scope.owner_sessions, scope.owner_grants, scope.owner_ceremonies,
            self._verifier, scope.owner_audit, scope.transactions,
        )
        receipt = grants.claim(bearer, operation)
        return OwnerWriteFence(
            authority, grants, scope.transactions, receipt, digest_owner_bearer(bearer), kind, target,
        )

    def invoke(self, action: str, bearer: str | None, arguments: dict):
        """Open and close the SQL graph on the same synchronous worker."""
        with self._database.open() as scope:
            authority = OwnerSessionAuthority(
                self._control, scope.owner_security, scope.owner_sessions, scope.owner_audit,
                scope.transactions,
            )
            if action == "authenticate":
                principal = authority.authenticate(bearer)
                return {"owner_uid": str(principal.owner_uid), "session_uid": str(principal.session_uid)}
            if action == "keepalive":
                authority.keep_alive(bearer)
                return {"status": "current"}
            if action == "logout":
                authority.logout(bearer, UUID(arguments["operation_uid"]))
                return {"status": "revoked"}
            if action in ("begin", "finish"):
                login = OwnerLogin(
                    self._control, scope.owner_security, scope.owner_sessions, scope.owner_ceremonies,
                    self._verifier, scope.owner_audit, scope.transactions,
                )
                if action == "begin":
                    options = login.begin()
                    return {"challenge_uid": str(options.challenge_uid),
                            "options": json.loads(options.options_json)}
                result = login.finish(
                    UUID(arguments["challenge_uid"]), _decode(arguments["credential_id"], 1024),
                    json.dumps(arguments["credential"], separators=(",", ":")).encode(),
                )
                return {"session_uid": str(result.session_uid), "bearer": result.bearer}
            if action not in ("fresh_begin", "fresh_finish"):
                raise RuntimeError("Unknown internal Owner action.")
            grants = OwnerFreshVerification(
                authority, scope.owner_sessions, scope.owner_grants, scope.owner_ceremonies,
                self._verifier, scope.owner_audit, scope.transactions,
            )
            operation = _operation(arguments)
            if action == "fresh_begin":
                return {"options": json.loads(grants.begin(bearer, operation))}
            grants.finish(
                bearer, operation, _decode(arguments["credential_id"], 1024),
                json.dumps(arguments["credential"], separators=(",", ":")).encode(),
            )
            return {"status": "verified"}


def configure_owner_api(app: FastAPI, control_path: Path, *, owner_api=None) -> None:
    """Install the production fail-closed Owner boundary outside existing workflow guards.

    The injection is for disposable tests and is not exposed via runtime settings.
    Existing mutations are held closed here until individually fenced.
    """
    api = owner_api if owner_api is not None else OwnerApi(app.state.database, control_path)
    if owner_api is None:
        app.state.owner_write_api = api
        from src.backend.services.api.capability_owner_api import configure_capability_owner

        configure_capability_owner(app)

    @app.middleware("http")
    async def owner_boundary(request: Request, call_next):
        """Require TLS, a native origin where supplied, and valid Owner authority."""
        path = request.url.path
        if request.scope["scheme"] != "https":
            return _deny(403, "Verified HTTPS is required.")
        if path in _HEALTH and request.method == "GET" and not request.url.query:
            return await call_next(request)
        origins = request.headers.getlist("origin")
        if path.startswith("/api/owner/operator"):
            if (
                request.method != "POST" or path not in _OPERATOR or request.scope.get("query_string")
                or request.scope.get("raw_path") != path.encode("ascii")
            ):
                return _deny(404, "Not found.")
            if origins or request.headers.getlist("cookie"):
                return _deny(403, "The private Lighthouse operator is required.")
            action, fields = _OPERATOR[path]
            try:
                proof = _operator_proof(request)
                arguments = await _body(request, fields)
                result = await run_in_threadpool(api.invoke_operator, action, proof, arguments)
                return JSONResponse(result, headers=_CACHE)
            except OwnerHeldOperationError:
                return _deny(409, "Operator operation is held for reconciliation.")
            except (OwnerAuthorizationError, ValueError, TypeError, KeyError):
                return _deny(401, "Valid operator authorization is required.")
            except (OwnerRecoveryRequiredError, PersistenceError, OSError):
                return _deny(503, "Operator authority is unavailable or requires recovery.")
        if origins and origins != ["https://tauri.localhost"]:
            return _deny(403, "The native Lighthouse client is required.")
        if path == _RECOVERY_STATUS:
            if (
                request.method != "GET" or request.scope.get("query_string")
                or request.scope.get("raw_path") != _RECOVERY_STATUS.encode()
            ):
                return _deny(404, "Not found.")
            status = await run_in_threadpool(api.public_status)
            return JSONResponse({"status": status}, headers=_CACHE)
        if (request.method, path) in _OWNER_ROUTES:
            return await call_next(request)
        try:
            await run_in_threadpool(api.invoke, "authenticate", _bearer(request), {})
        except OwnerAuthorizationError:
            return _deny(401, "Valid Owner authorization is required.")
        except (OwnerRecoveryRequiredError, PersistenceError, OSError):
            return _deny(503, "Owner authorization is unavailable or requires recovery.")
        if request.method != "GET" and not (
            owner_api is None and request.method == "POST"
            and (is_fenced_write(path) or is_session_workflow(path))
        ):
            return _deny(503, "This operation requires the integrated Owner write fence.")
        response = await call_next(request)
        response.headers.update(_CACHE)
        return response

    routes = (
        ("/api/owner/session/begin", "POST", "begin", set()),
        ("/api/owner/session/finish", "POST", "finish", {
            "challenge_uid", "credential_id", "credential",
        }),
        ("/api/owner/session", "GET", "authenticate", None),
        ("/api/owner/session/keepalive", "POST", "keepalive", set()),
        ("/api/owner/session/logout", "POST", "logout", {"operation_uid"}),
        ("/api/owner/fresh/begin", "POST", "fresh_begin", {
            "operation_uid", "method", "path", "body_digest",
        }),
        ("/api/owner/fresh/finish", "POST", "fresh_finish", {
            "operation_uid", "method", "path", "body_digest", "credential_id", "credential",
        }),
    )

    def handler(action: str, fields: set[str] | None):
        """Build exactly one route handler with its declared bounded input shape."""
        async def dispatch(request: Request):
            try:
                args = {} if fields is None else await _body(request, fields)
                bearer = None if action in {"begin", "finish"} else _bearer(request)
                result = await run_in_threadpool(api.invoke, action, bearer, args)
                return JSONResponse(result, headers=_CACHE)
            except OwnerHeldOperationError:
                return _deny(409, "Owner operation is held for reconciliation.")
            except (OwnerAuthorizationError, ValueError, TypeError, KeyError):
                return _deny(401, "Valid Owner authorization is required.")
            except (OwnerRecoveryRequiredError, PersistenceError, OSError):
                return _deny(503, "Owner authorization is unavailable or requires recovery.")
        return dispatch

    for path, method, action, fields in routes:
        app.add_api_route(path, handler(action, fields), methods=[method], name=f"owner_{action}")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
