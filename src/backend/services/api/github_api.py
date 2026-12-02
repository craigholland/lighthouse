"""Own loopback authorization delivery, request security and concrete composition.

Transport validates browser admission and translates safe outcomes. Services
own registration policy; provider/store adapters own external I/O. Process-local
CSRF is browser protection, not authenticated multi-agent authorization.
"""

import hmac
import secrets
from uuid import UUID

from fastapi import FastAPI, Request
from starlette.concurrency import run_in_threadpool

from src.backend.domain.errors.owner_security import (
    OwnerAuthorizationError, OwnerHeldOperationError, OwnerRecoveryRequiredError,
)
from src.backend.domain.owner_audit import AuditEventKind, AuditTarget
from src.backend.services.api.owner_api import write_arguments
from src.backend.services.api.registry_routes import registry_write
from src.backend.services.api.runtime_owner_routes import owner_body_limit, runtime_owner_write
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from src.backend.domain.errors.persistence import PersistenceError
from src.backend.infrastructure.database.sqlalchemy.session import Database
from src.backend.services.github_authorization import GithubAuthorizationService
from src.backend.domain.errors.github import CredentialError, FlowError, ProviderError
from src.backend.services.repo_account_registration import RepoAccountRegistrationService
from src.backend.services.repo_account_service import RepoAccountService
from src.backend.services.account_authorization import AccountAuthorizationService

ORIGINS = {"http://127.0.0.1:1420", "http://localhost:1420", "http://tauri.localhost", "https://tauri.localhost", "tauri://localhost"}
BOOTSTRAP = "/api/github/configuration"


def _protected_path(path: str, method: str) -> bool:
    """Identify workflow routes requiring local-session security, separately from metadata GETs."""
    return (path.startswith("/api/github/")
            or path.startswith("/api/repo-accounts/") and path.endswith(("/authorization/check", "/repositories"))
            or method == "POST" and (path == "/api/projects" or registry_write(path) or runtime_owner_write(path)))


class GithubRequestBoundary:
    """ASGI guard for trusted browser access, CSRF, body bounds and safe response caching.

    Exact allowed Origin is required for mutations. Protected GETs may instead use
    browser-controlled same-origin fetch metadata; bootstrap alone omits CSRF.
    The boundary buffers route-bounded body bytes before inner parsing, requires JSON
    for POST and preserves no-store/nosniff response headers. It does not authenticate
    agent identity, authorize project roles or replace the host/CORS layers.
    """

    def __init__(self, app, *, csrf_token: str):
        """Retain the inner ASGI app and the composing process's CSRF capability.

        Args:
            app: Next middleware/application boundary.
            csrf_token: Random process-local browser-session token, not a provider token.

        Construction starts no workflow and performs no storage/network operation.
        """
        self.app = app
        self.csrf_token = csrf_token

    async def __call__(self, scope, receive, send):
        """Admit one protected request or return a bounded, safe rejection.

        Non-HTTP/unprotected traffic and preflight continue inward. Protected requests
        require trusted origin evidence and, except bootstrap, matching CSRF. Invalid
        media types/body sizes are rejected before endpoint parsing. Client disconnect
        stops request buffering; this does not cancel a provider operation already
        running on a worker. Security state is shared only within this app process.
        """
        if scope["type"] != "http" or not _protected_path(scope["path"], scope["method"]):
            return await self.app(scope, receive, send)
        if scope["method"] == "OPTIONS":
            return await self.app(scope, receive, send)
        headers = scope["headers"]
        origin_values = [value.decode("latin1") for key, value in headers if key.lower() == b"origin"]
        values = {key.lower(): value.decode("latin1") for key, value in headers}

        async def reject(code, message):
            """Send a curated error with no-store/security headers and trusted-origin CORS only.

            This keeps legitimate browser error responses readable without allowing an
            untrusted Origin to retrieve the session capability or provider state.
            """
            response_headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Cross-Origin-Resource-Policy": "same-origin"}
            if len(origin_values) == 1 and origin_values[0] in ORIGINS:
                response_headers.update({"Access-Control-Allow-Origin": origin_values[0], "Vary": "Origin"})
            response = JSONResponse({"detail": message}, status_code=code, headers=response_headers)
            await response(scope, receive, send)

        bootstrap = scope["path"] == BOOTSTRAP and scope["method"] == "GET"
        trusted = len(origin_values) == 1 and origin_values[0] in ORIGINS
        if scope["method"] == "GET" and not origin_values and values.get(b"sec-fetch-site") == "same-origin":
            trusted = True
        if not trusted:
            return await reject(403, "A trusted Lighthouse Origin is required.")
        if not bootstrap and not hmac.compare_digest(values.get(b"x-lighthouse-csrf", "").encode("latin1"), self.csrf_token.encode("ascii")):
            return await reject(403, "Lighthouse session validation failed. Reload configuration.")
        if scope["method"] == "POST" and values.get(b"content-type", "").split(";", 1)[0].strip().lower() != "application/json":
            return await reject(415, "Use a JSON request.")
        maximum = owner_body_limit(scope["path"]) if scope["method"] == "POST" else 4096
        length = values.get(b"content-length")
        if length is not None and (len(length) > 9 or not length.isdecimal() or int(length) > maximum):
            return await reject(413, "Request is too large.")
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > maximum:
                return await reject(413, "Request is too large.")
            body.extend(chunk)
            if not message.get("more_body", False):
                break
        sent = False

        async def bounded_receive():
            """Replay the already size-checked request body once to the inner ASGI consumer.

            Later receive calls delegate to the original channel for normal disconnect
            behavior; body parsing never bypasses the earlier byte limit.
            """
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        async def no_store(message):
            """Replace cache policy and attach security headers before forwarding response events."""
            if message["type"] == "http.response.start":
                message["headers"] = [(key, value) for key, value in message.get("headers", []) if key.lower() != b"cache-control"] + [(b"cache-control", b"no-store"), (b"x-content-type-options", b"nosniff"), (b"cross-origin-resource-policy", b"same-origin")]
            await send(message)

        await self.app(scope, bounded_receive, no_store)


class EmptyRequest(BaseModel):
    """Require an explicit empty JSON object and reject unexpected workflow input fields."""

    model_config = ConfigDict(extra="forbid")


class SelectionRequest(BaseModel):
    """Accept only an opaque candidate key and optional label at the transport boundary.

    Account identity comes from backend evidence, never browser-supplied owner IDs,
    login/type or credentials. The candidate pattern validates shape, not authority.
    """

    model_config = ConfigDict(extra="forbid")
    candidate_id: str = Field(strict=True, pattern=r"^[A-Za-z0-9_-]{32}$")
    label: str = Field(default="", strict=True)


def configure_github(app: FastAPI, database: Database, *, authorization: GithubAuthorizationService, registration: RepoAccountRegistrationService, account_authorization: AccountAuthorizationService, credential_probe=None) -> None:
    """Compose and register local workflow delivery without running authorization.

    Args:
        app: Outer FastAPI application receiving middleware and routes.
        database: Explicit PostgreSQL factory; services choose short transaction scopes.
        authorization: Explicit process-local device-attempt service.
        registration: Explicit persistent account Save service.
        account_authorization: Explicit current-access verifier, sharing approved capabilities.
        credential_probe: Optional bounded outer readiness refresh, before database access.

    A random CSRF capability and attempts are process-local. Provider/store
    construction accesses no entry or provider; schema readiness is checked only
    on requests. No App secret, private key or automatic installation is introduced.
    """
    csrf = secrets.token_urlsafe(32)
    app.add_middleware(GithubRequestBoundary, csrf_token=csrf)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, error):
        """Sanitize protected request validation errors without echoing invalid input.

        Existing unprotected metadata validation retains FastAPI's normal translation.
        """
        if _protected_path(request.url.path, request.method):
            return JSONResponse({"detail": "Invalid registration request."}, status_code=422)
        return await request_validation_exception_handler(request, error)

    def call(operation, *, probe_credentials=True):
        """Translate classified flow/provider/vault/storage failures into curated HTTP JSON.

        FlowError storage maps to 503, account_not_found to 404, unknown/inactive
        attempts to 410, and other flow codes (including unconfigured and
        credential_store) to 409. ProviderError, CredentialError and the handled
        storage/value/lookup failures map to 503. This does not catch every
        programming error or report success after an uncertain persistence outcome.
        """
        try:
            if probe_credentials and credential_probe:
                credential_probe()
            return operation()
        except OwnerHeldOperationError:
            return JSONResponse({"code": "owner_operation_held"}, status_code=409)
        except OwnerAuthorizationError:
            return JSONResponse({"code": "owner_authorization_required"}, status_code=401)
        except OwnerRecoveryRequiredError:
            return JSONResponse({"code": "owner_recovery_required"}, status_code=503)
        except FlowError as error:
            messages = {
                "unconfigured": "Configure the Lighthouse GitHub App client ID and slug first.",
                "credential_store": "Protected credential storage is unavailable.",
                "storage": "Registration storage is unavailable or its schema is not ready.",
                "unknown_attempt": "Authorization attempt is unknown or has expired. Connect GitHub again.",
                "inactive_attempt": "Authorization is cancelled, expired or already consumed.",
                "invalid_candidate": "Select a current eligible account from this authorization attempt.",
                "not_authorized": "Complete GitHub authorization first.",
                "identity_changed": "GitHub access changed. Refresh eligible accounts or reconnect.",
                "metadata_conflict": "Stored account type conflicts with GitHub. Metadata needs an explicit correction before authorization can be saved.",
                "registration_uncertain": "Registration could not be confirmed. Check the account after storage recovers; protected credentials were retained safely.",
                "credential_cleanup": "Registration failed and protected credential cleanup requires attention.",
                "busy": "An operation is already in progress. Wait for its result.",
                "account_not_found": "Repo Account not found.",
            }
            status = 404 if error.code == "account_not_found" else 410 if error.code in ("unknown_attempt", "inactive_attempt") else 503 if error.code == "storage" else 409
            return JSONResponse({"detail": messages.get(error.code, "Authorization requires attention."), "code": error.code}, status_code=status)
        except ProviderError as error:
            message = "GitHub is unavailable or rate limited. Retry after waiting." if error.kind in ("unavailable", "rate_limited") else "GitHub authorization could not be verified. Check App setup or reconnect."
            return JSONResponse({"detail": message}, status_code=503)
        except CredentialError:
            return JSONResponse({"detail": "Protected credential storage failed. No plaintext fallback was used; registration was not confirmed."}, status_code=503)
        except (PersistenceError, ValueError, OSError, LookupError):
            return JSONResponse({"detail": "Registration storage is unavailable or invalid. Registration was not confirmed; check stored accounts after recovery."}, status_code=503)

    def with_database(operation):
        """Compose request-owned account/binding capabilities on one route worker.

        Args:
            operation: Call receiving account, binding and explicit transaction capabilities.

        Returns:
            The operation's result after the connection is closed.

        No transaction surrounds the yielded workflow. Services choose short phases;
        account/binding writes share one scope, with protected-store I/O outside it.
        """
        with database.open() as scope:
            accounts = RepoAccountService(scope.accounts, scope.transactions)
            return operation(accounts, scope.bindings, scope.transactions)

    def ready() -> bool:
        """Check migrated account/binding tables through an explicit short database scope.

        Return False for unavailable/invalid storage instead of creating files/tables.
        This is readiness, not a successful protected write or current GitHub check.
        """
        def inspect(accounts, bindings, transactions):
            """Read both migrated tables in a short scope without external I/O."""
            with transactions.transaction():
                accounts.list()
                bindings.get(UUID(int=0))
        try:
            with_database(inspect)
            return True
        except (PersistenceError, ValueError, OSError):
            return False

    @app.get(BOOTSTRAP)
    def configuration():
        """Return public readiness and process CSRF to an admitted local browser.

        App configuration, schema readability and protected store availability gate start;
        they do not establish live provider compatibility or credential writeability.
        """
        if credential_probe:
            credential_probe()
        storage = ready()
        configured, protected = authorization.configured, authorization.protected_storage_available
        message = "Ready to connect GitHub." if configured and protected and storage else "Configure the Lighthouse GitHub App, provision PostgreSQL, and unseal and authenticate protected credential storage."
        return {"configured": configured, "can_start": configured and protected and storage, "message": message, "csrf_token": csrf}

    @app.post("/api/github/authorizations")
    async def start_authorization(request: Request, body: EmptyRequest):
        """Start a device attempt only after explicit existing-storage readiness, returning public instructions."""
        def start():
            """Require provisioned readable storage before delegating device-grant initiation."""
            if not ready():
                raise FlowError("storage")
            return authorization.start()
        api = getattr(request.app.state, "owner_write_api", None)
        if api is None:
            return await run_in_threadpool(call, start)
        try:
            bearer, bound = await write_arguments(request)
        except OwnerAuthorizationError:
            return JSONResponse({"code": "owner_authorization_required"}, status_code=401)

        def authorized_start():
            with database.open() as scope:
                fence = api.admit_write(
                    scope, bearer, bound, AuditEventKind.GITHUB_AUTHORIZATION,
                    AuditTarget.GITHUB_AUTHORIZATION,
                )
                try:
                    if credential_probe:
                        credential_probe()
                    result = start()
                except Exception as failure:
                    fence.record_failure(failure)
                    raise
                try:
                    control = fence.prepare_final()
                    with scope.transactions.transaction():
                        fence.require_final(control)
                        fence.record_success(None)
                except (OwnerAuthorizationError, OwnerRecoveryRequiredError, PersistenceError):
                    # A provider attempt already exists. Do not reveal it as a
                    # new successful action or retry if final authority is lost.
                    fence.record_failure(PersistenceError(outcome_unknown=True))
                    raise OwnerHeldOperationError() from None
                return result

        return await run_in_threadpool(call, authorized_start, probe_credentials=False)

    @app.get("/api/github/authorizations/{attempt_id}")
    def authorization_status(attempt_id: str):
        """Return a retained public attempt snapshot without exchanging tokens or checking provider health."""
        return call(lambda: authorization.status(attempt_id), probe_credentials=False)

    @app.post("/api/github/authorizations/{attempt_id}/poll")
    def poll_authorization(attempt_id: str, body: EmptyRequest):
        """Request one service-admitted polling step; timing, late-result rejection and state belong to the service."""
        return call(lambda: authorization.poll(attempt_id))

    @app.post("/api/github/authorizations/{attempt_id}/cancel")
    def cancel_authorization(attempt_id: str, body: EmptyRequest):
        """Discard the retained attempt through the service and return its public outcome.

        An admitted persistence commit cannot be undone here. Cancellation clears local
        secrets but does not stop an already executing provider call or revoke a grant.
        """
        return call(lambda: authorization.cancel(attempt_id), probe_credentials=False)

    def candidates(attempt_id, refresh=False):
        """Translate current/refreshed backend candidates and annotate already-stored owners.

        Only opaque keys, presentation fields and an existing local account UUID reach
        the browser. Metadata reads remain read-only and candidate IDs remain scoped
        to verified attempt state; no browser identity becomes authority.
        """
        rows = authorization.candidates(attempt_id, refresh=refresh)
        existing = with_database(lambda accounts, bindings, transactions: accounts.list())
        return {"candidates": [{"candidate_id": key, "login": owner.login, "account_type": owner.account_type, "repo_account_uid": next((str(row.uid) for row in existing if row.github_id == owner.github_id), None)} for key, owner in rows]}

    @app.get("/api/github/authorizations/{attempt_id}/candidates")
    def eligible_accounts(attempt_id: str):
        """Return the current verified candidate generation without a new provider discovery."""
        return call(lambda: candidates(attempt_id), probe_credentials=False)

    @app.post("/api/github/authorizations/{attempt_id}/candidates/refresh")
    def refresh_candidates(attempt_id: str, body: EmptyRequest):
        """Invalidate old candidate keys and request explicit fresh discovery before translating results."""
        return call(lambda: candidates(attempt_id, refresh=True))

    @app.post("/api/github/authorizations/{attempt_id}/registration")
    async def register_account(attempt_id: str, request: Request, body: SelectionRequest):
        """Save one explicitly selected candidate through narrowly scoped writable storage.

        Only candidate ID/label are accepted. Failures are safely translated; success
        returns persisted account output, duplicate/reconnect status, warning and a
        point-in-time authorization observation, never provider credentials.
        """
        def save(accounts, bindings, transactions, fence=None):
            """Translate a confirmed registration result into the public response shape.

            The supplied service/port are request-owned. Matching completed attempts can
            recover a lost acknowledgement without performing another registration.
            """
            result = registration.register(
                attempt_id, body.candidate_id, body.label, accounts, bindings,
                transactions=transactions, owner_fence=fence,
            )
            return {"account": result.account.model_dump(mode="json"), "already_registered": result.already_registered, "authorization": {"state": "completed", "message": "Authorization completed: selected account saved with protected credentials.", "checked_at": result.checked_at}, "warning": result.warning}
        api = getattr(request.app.state, "owner_write_api", None)
        if api is None:
            return await run_in_threadpool(call, lambda: with_database(save))
        try:
            bearer, bound = await write_arguments(request)
        except OwnerAuthorizationError:
            return JSONResponse({"code": "owner_authorization_required"}, status_code=401)

        def authorized_save():
            with database.open() as scope:
                fence = api.admit_write(
                    scope, bearer, bound, AuditEventKind.REPO_ACCOUNT_SAVE, AuditTarget.REPO_ACCOUNT,
                )
                try:
                    if credential_probe:
                        credential_probe()
                    accounts = RepoAccountService(scope.accounts, scope.transactions)
                    return save(accounts, scope.bindings, scope.transactions, fence)
                except Exception as failure:
                    fence.record_failure(failure)
                    raise

        return await run_in_threadpool(call, authorized_save, probe_credentials=False)

    @app.post("/api/repo-accounts/{repo_account_uid}/authorization/check")
    def check_authorization(repo_account_uid: UUID, request: Request, body: EmptyRequest):
        """Explicitly verify retained access, allowing guarded refresh through existing-only writes.

        The result distinguishes unchecked/attention/unavailable from a successful
        current observation. A stored account or binding alone never supplies health.
        """
        def check():
            with database.open() as scope:
                local_api = getattr(request.app.state, "owner_write_api", None)
                fence = local_api.session_fence(scope, request) if local_api else None
                return account_authorization.check(
                    repo_account_uid, RepoAccountService(scope.accounts, scope.transactions),
                    scope.bindings, transactions=scope.transactions, owner_fence=fence,
                )
        return call(check)
