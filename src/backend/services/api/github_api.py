"""Own loopback authorization delivery, request security and concrete composition.

Transport validates browser admission and translates safe outcomes. Services
own registration policy; provider/store adapters own external I/O. Process-local
CSRF is browser protection, not authenticated multi-agent authorization.
"""

import hmac
import os
import secrets
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from src.backend.infrastructure.adapters.github.github_authorization import GithubAuthorization
from src.backend.infrastructure.adapters.github.windows_credentials import WindowsCredentialStore
from src.backend.infrastructure.adapters.sqlite.sqlite_adapter import SQLiteAdapter
from src.backend.infrastructure.database.github_authorization_db import GithubAuthorizationDB
from src.backend.infrastructure.database.repo_account_db import RepoAccountDB
from src.backend.services.github_authorization import GithubAuthorizationService
from src.backend.domain.errors.github import CredentialError, FlowError, ProviderError
from src.backend.services.repo_account_registration import RepoAccountRegistrationService
from src.backend.services.repo_account_service import RepoAccountService

ORIGINS = {"http://127.0.0.1:1420", "http://localhost:1420", "http://tauri.localhost", "tauri://localhost"}
BOOTSTRAP = "/api/github/configuration"


def _protected_path(path: str) -> bool:
    """Identify workflow routes requiring local-session security, separately from metadata GETs."""
    return path.startswith("/api/github/") or path.startswith("/api/repo-accounts/") and path.endswith("/authorization/check")


class GithubRequestBoundary:
    """ASGI guard for trusted browser access, CSRF, body bounds and safe response caching.

    Exact allowed Origin is required for mutations. Protected GETs may instead use
    browser-controlled same-origin fetch metadata; bootstrap alone omits CSRF.
    The boundary buffers at most 4096 body bytes before inner parsing, requires JSON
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
        if scope["type"] != "http" or not _protected_path(scope["path"]):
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
        length = values.get(b"content-length")
        if length is not None and (len(length) > 9 or not length.isdecimal() or int(length) > 4096):
            return await reject(413, "Request is too large.")
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > 4096:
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


def configure_github(app: FastAPI, database: Path, registration: RepoAccountRegistrationService | None = None) -> None:
    """Compose and register local workflow delivery without running authorization.

    Args:
        app: Outer FastAPI application receiving middleware and routes.
        database: Resolved explicit database used by request-scoped storage.
        registration: Optional injected service for deterministic tests; absent
            input composes public client/slug configuration and Windows storage.

    A random CSRF capability and attempts are process-local. Provider/store
    construction accesses no entry or provider; schema readiness is checked only
    on requests. No App secret, private key or automatic installation is introduced.
    """
    if registration is None:
        provider = None
        client_id, slug = os.getenv("LIGHTHOUSE_GITHUB_APP_CLIENT_ID", ""), os.getenv("LIGHTHOUSE_GITHUB_APP_SLUG", "")
        if client_id and slug:
            try:
                provider = GithubAuthorization(client_id, slug)
            except ValueError:
                pass
        registration = RepoAccountRegistrationService(GithubAuthorizationService(provider, WindowsCredentialStore(str(database))))
    authorization = registration.authorization
    csrf = secrets.token_urlsafe(32)
    app.add_middleware(GithubRequestBoundary, csrf_token=csrf)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, error):
        """Sanitize protected request validation errors without echoing invalid input.

        Existing unprotected metadata validation retains FastAPI's normal translation.
        """
        if _protected_path(request.url.path):
            return JSONResponse({"detail": "Invalid registration request."}, status_code=422)
        return await request_validation_exception_handler(request, error)

    def call(operation):
        """Translate classified flow/provider/vault/storage failures into curated HTTP JSON.

        FlowError storage maps to 503, account_not_found to 404, unknown/inactive
        attempts to 410, and other flow codes (including unconfigured and
        credential_store) to 409. ProviderError, CredentialError and the handled
        storage/value/lookup failures map to 503. This does not catch every
        programming error or report success after an uncertain persistence outcome.
        """
        try:
            return operation()
        except FlowError as error:
            messages = {
                "unconfigured": "Configure the Lighthouse GitHub App client ID and slug first.",
                "credential_store": "Windows protected credential storage is unavailable.",
                "storage": "Explicitly provision the selected existing Repo Account and authorization tables first.",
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
        except (sqlite3.Error, ValueError, OSError, LookupError):
            return JSONResponse({"detail": "Registration storage is unavailable or invalid. Metadata may exist without an authorization binding. Retry safely after checking provisioning."}, status_code=503)

    def with_database(operation, *, writable=False):
        """Compose request-owned account/binding capabilities on one route worker.

        Args:
            operation: Application call receiving the metadata service and binding port.
            writable: Open existing-only mode=rw when true, strict mode=ro otherwise.

        Returns:
            The operation's result after the connection is closed.

        Initialization is always disabled. Each repository operation owns its SQL
        transaction; this connection scope adds no multi-call/vault atomicity.
        """
        with closing(SQLiteAdapter(database, read_only=not writable, existing_only=writable)) as adapter:
            accounts = RepoAccountService(RepoAccountDB(adapter, initialize_schema=False))
            bindings = GithubAuthorizationDB(adapter, initialize_schema=False)
            return operation(accounts, bindings)

    def ready() -> bool:
        """Check existing account/binding schemas through strict read-only access.

        Return False for unavailable/invalid storage instead of creating files/tables.
        This is readiness, not a successful protected write or current GitHub check.
        """
        try:
            with_database(lambda accounts, bindings: (accounts.list(), bindings.get(UUID(int=0))))
            return True
        except (sqlite3.Error, ValueError, OSError):
            return False

    @app.get(BOOTSTRAP)
    def configuration():
        """Return public readiness and process CSRF to an admitted local browser.

        App configuration, schema readability and native store availability gate start;
        they do not establish live provider compatibility or credential writeability.
        """
        storage = ready()
        configured, protected = authorization.configured, authorization.credentials.available
        message = "Ready to connect GitHub." if configured and protected and storage else "Configure LIGHTHOUSE_GITHUB_APP_CLIENT_ID and LIGHTHOUSE_GITHUB_APP_SLUG, provision the selected database, and use Windows protected credential storage."
        return {"configured": configured, "can_start": configured and protected and storage, "message": message, "csrf_token": csrf}

    @app.post("/api/github/authorizations")
    def start_authorization(body: EmptyRequest):
        """Start a device attempt only after explicit existing-storage readiness, returning public instructions."""
        def start():
            """Require provisioned readable storage before delegating device-grant initiation."""
            if not ready():
                raise FlowError("storage")
            return authorization.start()
        return call(start)

    @app.get("/api/github/authorizations/{attempt_id}")
    def authorization_status(attempt_id: str):
        """Return a retained public attempt snapshot without exchanging tokens or checking provider health."""
        return call(lambda: authorization.status(attempt_id))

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
        return call(lambda: authorization.cancel(attempt_id))

    def candidates(attempt_id, refresh=False):
        """Translate current/refreshed backend candidates and annotate already-stored owners.

        Only opaque keys, presentation fields and an existing local account UUID reach
        the browser. Metadata reads remain read-only and candidate IDs remain scoped
        to verified attempt state; no browser identity becomes authority.
        """
        rows = authorization.candidates(attempt_id, refresh=refresh)
        existing = with_database(lambda accounts, bindings: accounts.list())
        return {"candidates": [{"candidate_id": key, "login": owner.login, "account_type": owner.account_type, "repo_account_uid": next((str(row.uid) for row in existing if row.github_id == owner.github_id), None)} for key, owner in rows]}

    @app.get("/api/github/authorizations/{attempt_id}/candidates")
    def eligible_accounts(attempt_id: str):
        """Return the current verified candidate generation without a new provider discovery."""
        return call(lambda: candidates(attempt_id))

    @app.post("/api/github/authorizations/{attempt_id}/candidates/refresh")
    def refresh_candidates(attempt_id: str, body: EmptyRequest):
        """Invalidate old candidate keys and request explicit fresh discovery before translating results."""
        return call(lambda: candidates(attempt_id, refresh=True))

    @app.post("/api/github/authorizations/{attempt_id}/registration")
    def register_account(attempt_id: str, body: SelectionRequest):
        """Save one explicitly selected candidate through narrowly scoped writable storage.

        Only candidate ID/label are accepted. Failures are safely translated; success
        returns persisted account output, duplicate/reconnect status, warning and a
        point-in-time authorization observation, never provider credentials.
        """
        def save(accounts, bindings):
            """Translate a confirmed registration result into the public response shape.

            The supplied service/port are request-owned. Matching completed attempts can
            recover a lost acknowledgement without performing another registration.
            """
            result = registration.register(attempt_id, body.candidate_id, body.label, accounts, bindings)
            return {"account": result.account.model_dump(mode="json"), "already_registered": result.already_registered, "authorization": {"state": "completed", "message": "Authorization completed: selected account saved with protected credentials.", "checked_at": result.checked_at}, "warning": result.warning}
        return call(lambda: with_database(save, writable=True))

    @app.post("/api/repo-accounts/{repo_account_uid}/authorization/check")
    def check_authorization(repo_account_uid: UUID, body: EmptyRequest):
        """Explicitly verify retained access, allowing guarded refresh through existing-only writes.

        The result distinguishes unchecked/attention/unavailable from a successful
        current observation. A stored account or binding alone never supplies health.
        """
        return call(lambda: with_database(lambda accounts, bindings: registration.check(repo_account_uid, accounts, bindings), writable=True))
