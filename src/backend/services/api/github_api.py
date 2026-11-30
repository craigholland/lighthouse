"""Loopback transport/composition for the bounded GitHub registration workflow."""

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
    return path.startswith("/api/github/") or path.startswith("/api/repo-accounts/") and path.endswith("/authorization/check")


class GithubRequestBoundary:
    def __init__(self, app, *, csrf_token: str):
        self.app = app
        self.csrf_token = csrf_token

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not _protected_path(scope["path"]):
            return await self.app(scope, receive, send)
        if scope["method"] == "OPTIONS":
            return await self.app(scope, receive, send)
        headers = scope["headers"]
        origin_values = [value.decode("latin1") for key, value in headers if key.lower() == b"origin"]
        values = {key.lower(): value.decode("latin1") for key, value in headers}

        async def reject(code, message):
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
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        async def no_store(message):
            if message["type"] == "http.response.start":
                message["headers"] = [(key, value) for key, value in message.get("headers", []) if key.lower() != b"cache-control"] + [(b"cache-control", b"no-store"), (b"x-content-type-options", b"nosniff"), (b"cross-origin-resource-policy", b"same-origin")]
            await send(message)

        await self.app(scope, bounded_receive, no_store)


class EmptyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SelectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidate_id: str = Field(strict=True, pattern=r"^[A-Za-z0-9_-]{32}$")
    label: str = Field(default="", strict=True)


def configure_github(app: FastAPI, database: Path, registration: RepoAccountRegistrationService | None = None) -> None:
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
        if _protected_path(request.url.path):
            return JSONResponse({"detail": "Invalid registration request."}, status_code=422)
        return await request_validation_exception_handler(request, error)

    def call(operation):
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
        with closing(SQLiteAdapter(database, read_only=not writable, existing_only=writable)) as adapter:
            accounts = RepoAccountService(RepoAccountDB(adapter, initialize_schema=False))
            bindings = GithubAuthorizationDB(adapter, initialize_schema=False)
            return operation(accounts, bindings)

    def ready() -> bool:
        try:
            with_database(lambda accounts, bindings: (accounts.list(), bindings.get(UUID(int=0))))
            return True
        except (sqlite3.Error, ValueError, OSError):
            return False

    @app.get(BOOTSTRAP)
    def configuration():
        storage = ready()
        configured, protected = authorization.configured, authorization.credentials.available
        message = "Ready to connect GitHub." if configured and protected and storage else "Configure LIGHTHOUSE_GITHUB_APP_CLIENT_ID and LIGHTHOUSE_GITHUB_APP_SLUG, provision the selected database, and use Windows protected credential storage."
        return {"configured": configured, "can_start": configured and protected and storage, "message": message, "csrf_token": csrf}

    @app.post("/api/github/authorizations")
    def start_authorization(body: EmptyRequest):
        def start():
            if not ready():
                raise FlowError("storage")
            return authorization.start()
        return call(start)

    @app.get("/api/github/authorizations/{attempt_id}")
    def authorization_status(attempt_id: str):
        return call(lambda: authorization.status(attempt_id))

    @app.post("/api/github/authorizations/{attempt_id}/poll")
    def poll_authorization(attempt_id: str, body: EmptyRequest):
        return call(lambda: authorization.poll(attempt_id))

    @app.post("/api/github/authorizations/{attempt_id}/cancel")
    def cancel_authorization(attempt_id: str, body: EmptyRequest):
        return call(lambda: authorization.cancel(attempt_id))

    def candidates(attempt_id, refresh=False):
        rows = authorization.candidates(attempt_id, refresh=refresh)
        existing = with_database(lambda accounts, bindings: accounts.list())
        return {"candidates": [{"candidate_id": key, "login": owner.login, "account_type": owner.account_type, "account_id": next((str(row.id) for row in existing if row.github_id == owner.github_id), None)} for key, owner in rows]}

    @app.get("/api/github/authorizations/{attempt_id}/candidates")
    def eligible_accounts(attempt_id: str):
        return call(lambda: candidates(attempt_id))

    @app.post("/api/github/authorizations/{attempt_id}/candidates/refresh")
    def refresh_candidates(attempt_id: str, body: EmptyRequest):
        return call(lambda: candidates(attempt_id, refresh=True))

    @app.post("/api/github/authorizations/{attempt_id}/registration")
    def register_account(attempt_id: str, body: SelectionRequest):
        def save(accounts, bindings):
            result = registration.register(attempt_id, body.candidate_id, body.label, accounts, bindings)
            return {"account": result.account.model_dump(mode="json"), "already_registered": result.already_registered, "authorization": {"state": "completed", "message": "Authorization completed: selected account saved with protected credentials.", "checked_at": result.checked_at}, "warning": result.warning}
        return call(lambda: with_database(save, writable=True))

    @app.post("/api/repo-accounts/{account_id}/authorization/check")
    def check_authorization(account_id: UUID, body: EmptyRequest):
        return call(lambda: with_database(lambda accounts, bindings: registration.check(account_id, accounts, bindings), writable=True))
